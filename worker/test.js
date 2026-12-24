// ink Worker 단위 테스트 — Node 24 내장 node:test + node:sqlite (추가 의존성 0)
//
//   node --test worker/test.js
//
// D1 대신 node:sqlite 메모리 DB 에 schema.sql 을 그대로 적용해 Worker 핸들러를 부른다.

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { DatabaseSync } from "node:sqlite";

import worker, { hash, same, seal, open, pick, brief } from "./index.js";

const here = dirname(fileURLToPath(import.meta.url));
const SCHEMA = readFileSync(join(here, "schema.sql"), "utf8");
const ZIP = join(here, "public", "ink.zip");
const ADMIN = "admin-token-local";
const KEY = Buffer.from(Array.from({ length: 32 }, (_, i) => (i * 7 + 3) % 256)).toString("base64");

function d1() {
  const db = new DatabaseSync(":memory:");
  db.exec(SCHEMA);
  const api = {
    prepare(sql) {
      const statement = db.prepare(sql);
      let args = [];
      const handle = {
        bind(...values) {
          args = values;
          return handle;
        },
        async first(column) {
          const row = statement.get(...args);
          if (!row) return null;
          const plain = { ...row };
          return column ? (plain[column] ?? null) : plain;
        },
        async all() {
          const rows = statement.all(...args);
          return { success: true, results: rows.map((row) => ({ ...row })), meta: {} };
        },
        async run() {
          const info = statement.run(...args);
          return {
            success: true,
            results: [],
            meta: { changes: Number(info.changes), last_row_id: Number(info.lastInsertRowid) },
          };
        },
      };
      return handle;
    },
  };
  return { db, api };
}

function setup(extra = {}) {
  const { db, api } = d1();
  const env = { DB: api, ADMIN, KEY, ...extra };
  return { db, env };
}

async function call(env, method, path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body !== undefined) headers.set("Content-Type", "application/json");
  if (options.admin) headers.set("Authorization", "Bearer " + options.admin);
  if (options.token) headers.set("Authorization", "Bearer " + options.token);
  const request = new Request("https://ink.test" + path, {
    method,
    headers,
    body: options.body === undefined
      ? undefined
      : typeof options.body === "string"
        ? options.body
        : JSON.stringify(options.body),
  });
  const response = await worker.fetch(request, env);
  const buffer = Buffer.from(await response.arrayBuffer());
  const text = buffer.toString("utf8");
  let data = null;
  if (!options.raw) {
    try {
      data = buffer.length ? JSON.parse(text) : null;
    } catch (error) {
      data = null;
    }
  }
  return { status: response.status, headers: response.headers, data, buffer, text };
}

function jar(overrides = {}) {
  const until = Math.floor(Date.now() / 1000) + 3600;
  return {
    schema: 1,
    captured: new Date().toISOString(),
    cookies: [
      { name: "NID_AUT", value: "secretaut", domain: ".naver.com", path: "/", secure: true, httpOnly: true, session: false, expirationDate: until },
      { name: "NID_SES", value: "secretses", domain: ".naver.com", path: "/", secure: true, httpOnly: true, session: true },
    ],
    ...overrides,
  };
}

async function issue(env, overrides = {}) {
  const answer = await call(env, "POST", "/tokens", { admin: ADMIN, body: { user: "deongdion", device: "chrome", ...overrides } });
  assert.equal(answer.status, 200, JSON.stringify(answer.data));
  assert.equal(answer.data.ok, true);
  return answer.data;
}

// ---------------------------------------------------------------------------
// 기본 · CORS
// ---------------------------------------------------------------------------

test("health 와 없는 경로", async () => {
  const { env } = setup();
  const health = await call(env, "GET", "/health");
  assert.equal(health.status, 200);
  assert.deepEqual(health.data, { ok: true });
  const alias = await call(env, "GET", "/v1/health");
  assert.equal(alias.status, 200);
  const missing = await call(env, "GET", "/nope");
  assert.equal(missing.status, 404);
  assert.equal(missing.data.code, "unknown");
});

test("CORS preflight", async () => {
  const { env } = setup();
  const answer = await call(env, "OPTIONS", "/session", {
    headers: { Origin: "chrome-extension://" + "a".repeat(32), "Access-Control-Request-Method": "PUT" },
  });
  assert.equal(answer.status, 204);
  assert.equal(answer.headers.get("Access-Control-Allow-Origin"), "*");
  assert.match(answer.headers.get("Access-Control-Allow-Headers"), /authorization/);
  assert.match(answer.headers.get("Access-Control-Allow-Methods"), /PUT/);
});

// ---------------------------------------------------------------------------
// 암호화 · 해시
// ---------------------------------------------------------------------------

test("SHA-256 해시와 상수 시간 비교", async () => {
  assert.equal(await hash("abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  assert.equal(await same("token-a", "token-a"), true);
  assert.equal(await same("token-a", "token-b"), false);
  assert.equal(await same("", ""), false);
  assert.equal(await same("a", ""), false);
});

test("AES-GCM seal/open 왕복과 다른 키 거부", async () => {
  const env = { KEY };
  const text = JSON.stringify({ cookies: [{ name: "NID_AUT", value: "x" }] });
  const sealed = await seal(text, env);
  assert.notEqual(sealed.blob, text);
  assert.ok(sealed.blob.length > 20 && sealed.iv.length > 10);
  assert.equal(await open(sealed.blob, sealed.iv, env), text);

  const other = { KEY: Buffer.alloc(32, 9).toString("base64") };
  await assert.rejects(() => open(sealed.blob, sealed.iv, other));

  const again = await seal(text, env);
  assert.notEqual(again.iv, sealed.iv); // 매번 새 IV
  assert.notEqual(again.blob, sealed.blob);
});

test("쿠키 필터 — NID_AUT·NID_SES 만, 나머지·만료·다른 도메인 제외", () => {
  const now = 1_800_000_000;
  const items = [
    { name: "NID_AUT", value: "a", domain: ".naver.com", path: "/", session: false, expirationDate: now + 60 },
    { name: "NID_SES", value: "b", domain: "naver.com", path: "/", session: true },
    { name: "NID_JST", value: "c", domain: ".naver.com", path: "/" },
    { name: "NID_AUT", value: "dup", domain: ".naver.com", path: "/" },
    { name: "NID_SES", value: "old", domain: ".naver.com", path: "/", expirationDate: now - 5 },
    { name: "NID_AUT", value: "evil", domain: "evil.com", path: "/" },
  ];
  const picked = pick(items, now);
  assert.deepEqual(picked.map((c) => c.name), ["NID_AUT", "NID_SES"]);
  assert.equal(picked[0].value, "a");
  assert.equal(picked[1].value, "b");
  const info = brief(picked);
  assert.equal(info.valid, true);
  assert.deepEqual(info.names, ["NID_AUT", "NID_SES"]);
  assert.ok(info.expires && info.expires.startsWith("20"));

  const expired = pick([{ name: "NID_AUT", value: "a", domain: ".naver.com", path: "/", expirationDate: now - 1 }], now);
  assert.deepEqual(expired, []);
});

// ---------------------------------------------------------------------------
// 관리자 — 토큰 발급 · 목록 · 폐기
// ---------------------------------------------------------------------------

test("관리자 인증 — 없거나 틀리면 401", async () => {
  const { env } = setup();
  const none = await call(env, "POST", "/tokens", { body: { user: "deongdion" } });
  assert.equal(none.status, 401);
  assert.equal(none.data.code, "denied");
  const wrong = await call(env, "POST", "/tokens", { admin: "nope", body: { user: "deongdion" } });
  assert.equal(wrong.status, 401);
  const list = await call(env, "GET", "/tokens");
  assert.equal(list.status, 401);
});

test("POST /tokens — 원문 1회, D1 엔 해시만", async () => {
  const { env, db } = setup();
  const issued = await issue(env);
  assert.equal(issued.user, "deongdion");
  assert.equal(issued.device, "chrome");
  assert.ok(issued.token.length >= 40);
  assert.ok(issued.id && issued.created);

  const rows = db.prepare("SELECT * FROM tokens").all();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].hash, await hash(issued.token));
  assert.equal(rows[0].revoked, null);
  assert.notEqual(rows[0].hash, issued.token);
  assert.ok(!JSON.stringify(rows).includes(issued.token));
  assert.deepEqual(Object.keys(rows[0]).sort(), ["blog", "created", "device", "hash", "id", "nick", "revoked", "role", "used", "user"]);
  assert.equal(rows[0].role, "agent");
  assert.equal(rows[0].blog, null);
  assert.equal(rows[0].nick, "");

  const users = db.prepare("SELECT * FROM users").all();
  assert.equal(users.length, 1);
  assert.equal(users[0].id, "deongdion");

  // 같은 유저로 두 번째 기기 — 유저는 하나만 남는다
  const second = await issue(env, { device: "whale" });
  assert.notEqual(second.token, issued.token);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM users").get().n, 1);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM tokens").get().n, 2);
});

test("POST /tokens 잘못된 입력 — 400", async () => {
  const { env } = setup();
  const none = await call(env, "POST", "/tokens", { admin: ADMIN, body: {} });
  assert.equal(none.status, 400);
  const bad = await call(env, "POST", "/tokens", { admin: ADMIN, body: { user: "has space" } });
  assert.equal(bad.status, 400);
  const device = await call(env, "POST", "/tokens", { admin: ADMIN, body: { user: "deongdion", device: "a/b" } });
  assert.equal(device.status, 400);
});

test("GET /tokens — 해시·원문 미노출, user 필터", async () => {
  const { env } = setup();
  const first = await issue(env);
  const other = await issue(env, { user: "second", device: "phone" });

  const listed = await call(env, "GET", "/tokens", { admin: ADMIN });
  assert.equal(listed.status, 200);
  assert.equal(listed.data.tokens.length, 2);
  assert.ok(!listed.text.includes(first.token));
  assert.ok(!listed.text.includes(other.token));
  assert.ok(!("hash" in listed.data.tokens[0]));

  const filtered = await call(env, "GET", "/tokens?user=second", { admin: ADMIN });
  assert.equal(filtered.data.tokens.length, 1);
  assert.equal(filtered.data.tokens[0].user, "second");
});

test("DELETE /tokens/:id — 즉시 폐기, 폐기된 토큰은 401", async () => {
  const { env } = setup();
  const issued = await issue(env);
  const before = await call(env, "PUT", "/session", { token: issued.token, body: jar() });
  assert.equal(before.status, 200);

  const gone = await call(env, "DELETE", `/tokens/${issued.id}`, { admin: ADMIN });
  assert.equal(gone.status, 200);
  assert.equal(gone.data.ok, true);
  assert.ok(gone.data.revoked);

  const after = await call(env, "PUT", "/session", { token: issued.token, body: jar() });
  assert.equal(after.status, 401);
  assert.equal(after.data.code, "denied");

  const again = await call(env, "DELETE", `/tokens/${issued.id}`, { admin: ADMIN });
  assert.equal(again.status, 200);
  assert.equal(again.data.already, true);

  const missing = await call(env, "DELETE", "/tokens/nope", { admin: ADMIN });
  assert.equal(missing.status, 404);
});

test("기기 토큰은 만료가 없다 — tokens 스키마에 expires 없음", () => {
  const { db } = setup();
  const columns = db.prepare("PRAGMA table_info(tokens)").all().map((row) => row.name);
  assert.deepEqual(columns.sort(), ["blog", "created", "device", "hash", "id", "nick", "revoked", "role", "used", "user"]);
  assert.ok(!columns.includes("expires"));
});

// ---------------------------------------------------------------------------
// 페어링 — 6자리 코드, 5분 TTL, 1회 소진, rate-limit
// ---------------------------------------------------------------------------

test("POST /pair → 6자리 코드, 약 5분 뒤 만료", async () => {
  const { env } = setup();
  const answer = await call(env, "POST", "/pair", { admin: ADMIN, body: { user: "deongdion", device: "chrome" } });
  assert.equal(answer.status, 200, JSON.stringify(answer.data));
  assert.match(answer.data.code, /^\d{6}$/);
  assert.equal(answer.data.user, "deongdion");
  assert.equal(answer.data.device, "chrome");
  const span = Date.parse(answer.data.expires) - Date.parse(answer.data.created);
  assert.equal(span, 300000);
  const without = await call(env, "POST", "/pair", { body: { user: "deongdion" } });
  assert.equal(without.status, 401);
});

test("POST /pair/claim — 1회 소진, 재사용·오류 코드·만료 거부", async () => {
  const { env, db } = setup();
  const first = await call(env, "POST", "/pair", { admin: ADMIN, body: { user: "deongdion", device: "chrome" } });
  const digits = first.data.code;

  const wrong = await call(env, "POST", "/pair/claim", { body: { code: "000000" }, headers: { "CF-Connecting-IP": "1.1.1.1" } });
  assert.equal(wrong.status, 400);
  assert.equal(wrong.data.code, "pair");

  const claimed = await call(env, "POST", "/pair/claim", { body: { code: digits }, headers: { "CF-Connecting-IP": "1.1.1.1" } });
  assert.equal(claimed.status, 200, JSON.stringify(claimed.data));
  assert.equal(claimed.data.ok, true);
  assert.equal(claimed.data.user, "deongdion");
  assert.equal(claimed.data.device, "chrome");
  assert.ok(claimed.data.token.length >= 40);
  assert.ok(db.prepare("SELECT used FROM codes WHERE code = ?").get(digits).used);

  const replay = await call(env, "POST", "/pair/claim", { body: { code: digits }, headers: { "CF-Connecting-IP": "1.1.1.1" } });
  assert.equal(replay.status, 400);
  assert.equal(replay.data.code, "pair");

  // 발급된 토큰은 영구 유효 — 바로 세션 저장에 쓴다
  const stored = await call(env, "PUT", "/session", { token: claimed.data.token, body: jar() });
  assert.equal(stored.status, 200);

  // 만료된 코드
  const second = await call(env, "POST", "/pair", { admin: ADMIN, body: { user: "deongdion", device: "whale" } });
  db.prepare("UPDATE codes SET expires = ? WHERE code = ?").run(new Date(Date.now() - 1000).toISOString(), second.data.code);
  const late = await call(env, "POST", "/pair/claim", { body: { code: second.data.code }, headers: { "CF-Connecting-IP": "2.2.2.2" } });
  assert.equal(late.status, 400);

  const shape = await call(env, "POST", "/pair/claim", { body: { code: "abcdef" }, headers: { "CF-Connecting-IP": "3.3.3.3" } });
  assert.equal(shape.status, 400);
});

test("POST /pair/claim — 실패가 쌓이면 rate-limit 429", async () => {
  const { env } = setup();
  const ip = "9.9.9.9";
  for (let i = 0; i < 10; i += 1) {
    const miss = await call(env, "POST", "/pair/claim", { body: { code: "123456" }, headers: { "CF-Connecting-IP": ip } });
    assert.equal(miss.status, 400);
  }
  const blocked = await call(env, "POST", "/pair/claim", { body: { code: "123456" }, headers: { "CF-Connecting-IP": ip } });
  assert.equal(blocked.status, 429);
  assert.equal(blocked.data.code, "limit");

  // 다른 IP 는 아직 괜찮다
  const other = await call(env, "POST", "/pair/claim", { body: { code: "123456" }, headers: { "CF-Connecting-IP": "8.8.8.8" } });
  assert.equal(other.status, 400);
});

// ---------------------------------------------------------------------------
// 세션 — PUT / GET / DELETE
// ---------------------------------------------------------------------------

test("PUT /session — 필터·암호화 저장, 응답에 쿠키 값 없음", async () => {
  const { env, db } = setup();
  const issued = await issue(env);
  const body = jar();
  body.cookies.push({ name: "EXTRA", value: "dropme", domain: ".naver.com", path: "/" });

  const stored = await call(env, "PUT", "/session", { token: issued.token, body });
  assert.equal(stored.status, 200, JSON.stringify(stored.data));
  assert.equal(stored.data.ok, true);
  assert.equal(stored.data.valid, true);
  assert.deepEqual(stored.data.names, ["NID_AUT", "NID_SES"]);
  assert.ok(stored.data.saved);
  assert.ok(!stored.text.includes("secretaut") && !stored.text.includes("secretses"));

  const rows = db.prepare("SELECT * FROM sessions").all();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].user, "deongdion");
  assert.equal(rows[0].blog, "default");
  assert.equal(rows[0].device, "chrome");
  assert.equal(rows[0].valid, 1);
  assert.equal(rows[0].names, "NID_AUT,NID_SES");
  assert.ok(!JSON.stringify(rows).includes("secretaut"));
  assert.ok(!JSON.stringify(rows).includes("secretses"));
  assert.ok(!JSON.stringify(rows).includes("dropme"));

  // 같은 유저·블로그에 다시 보내면 덮어쓴다(PK user, blog)
  const fresh = jar();
  fresh.cookies[0].value = "newaut";
  const again = await call(env, "PUT", "/session", { token: issued.token, body: fresh });
  assert.equal(again.status, 200);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM sessions").get().n, 1);
  const got = await call(env, "GET", "/session", { token: issued.token });
  assert.equal(got.data.state.cookies[0].value, "newaut");
});

test("PUT /session — blog 옵션과 별칭 POST /v1/session", async () => {
  const { env } = setup();
  const issued = await issue(env);
  const stored = await call(env, "PUT", "/session?blog=myblog", { token: issued.token, body: jar() });
  assert.equal(stored.status, 200);
  assert.equal(stored.data.blog, "myblog");

  const legacy = await call(env, "POST", "/v1/session", { token: issued.token, body: jar({ blog: "other" }) });
  assert.equal(legacy.status, 200);
  assert.equal(legacy.data.blog, "other");

  const named = await call(env, "GET", "/session?blog=myblog", { token: issued.token });
  assert.equal(named.status, 200);
  assert.equal(named.data.blog, "myblog");
});

test("GET /session — 복호화 반환, ?meta=1 은 메타만", async () => {
  const { env } = setup();
  const issued = await issue(env);
  await call(env, "PUT", "/session", { token: issued.token, body: jar() });

  const full = await call(env, "GET", "/session", { token: issued.token });
  assert.equal(full.status, 200);
  assert.equal(full.data.ok, true);
  assert.equal(full.data.source, "cache");
  assert.equal(full.data.valid, true);
  assert.deepEqual(full.data.names, ["NID_AUT", "NID_SES"]);
  assert.equal(full.data.state.cookies.length, 2);
  const values = Object.fromEntries(full.data.state.cookies.map((c) => [c.name, c.value]));
  assert.deepEqual(values, { NID_AUT: "secretaut", NID_SES: "secretses" });
  assert.deepEqual(full.data.state.origins, []);

  const meta = await call(env, "GET", "/session?meta=1", { token: issued.token });
  assert.equal(meta.status, 200);
  assert.equal(meta.data.meta, true);
  assert.equal(meta.data.source, "cache");
  assert.equal(meta.data.valid, true);
  assert.deepEqual(meta.data.names, ["NID_AUT", "NID_SES"]);
  assert.equal(meta.data.blog, "default");
  assert.ok(meta.data.updated && meta.data.expires);
  assert.ok(!("state" in meta.data) && !("cookies" in meta.data));
  assert.ok(!meta.text.includes("secretaut") && !meta.text.includes("secretses"));
});

test("GET /session — 다른 유저 세션은 보이지 않는다", async () => {
  const { env } = setup();
  const mine = await issue(env);
  const other = await issue(env, { user: "second", device: "phone" });
  await call(env, "PUT", "/session", { token: mine.token, body: jar() });

  const peek = await call(env, "GET", "/session", { token: other.token });
  assert.equal(peek.status, 404);
  assert.equal(peek.data.code, "missing");

  const drop = await call(env, "DELETE", "/session", { token: other.token });
  assert.equal(drop.status, 200);
  assert.equal(drop.data.deleted, 0);
  const still = await call(env, "GET", "/session", { token: mine.token });
  assert.equal(still.status, 200);
});

test("DELETE /session — 세션 삭제", async () => {
  const { env } = setup();
  const issued = await issue(env);
  await call(env, "PUT", "/session", { token: issued.token, body: jar() });

  const gone = await call(env, "DELETE", "/session", { token: issued.token });
  assert.equal(gone.status, 200);
  assert.equal(gone.data.ok, true);
  assert.equal(gone.data.deleted, 1);

  const empty = await call(env, "GET", "/session", { token: issued.token });
  assert.equal(empty.status, 404);
});

test("PUT /session — 잘못된 요청 거부", async () => {
  const { env } = setup();
  const issued = await issue(env);

  const one = jar();
  one.cookies.pop();
  const absent = await call(env, "PUT", "/session", { token: issued.token, body: one });
  assert.equal(absent.status, 400);
  assert.equal(absent.data.code, "corrupt");

  const schema = await call(env, "PUT", "/session", { token: issued.token, body: jar({ schema: 2 }) });
  assert.equal(schema.status, 400);

  const expired = jar();
  expired.cookies[0].expirationDate = Math.floor(Date.now() / 1000) - 5;
  const old = await call(env, "PUT", "/session", { token: issued.token, body: expired });
  assert.equal(old.status, 400);

  const huge = jar();
  huge.cookies[0].value = "x".repeat(9000);
  const big = await call(env, "PUT", "/session", { token: issued.token, body: huge });
  assert.equal(big.status, 413);

  const wrong = await call(env, "PUT", "/session", { token: "not-a-token", body: jar() });
  assert.equal(wrong.status, 401);
  const none = await call(env, "PUT", "/session", { body: jar() });
  assert.equal(none.status, 401);
  const bogus = await call(env, "PUT", "/session", { token: issued.token, body: jar({ blog: "a/b" }) });
  assert.equal(bogus.status, 400);
});

// ---------------------------------------------------------------------------
// /download — 확장 zip
// ---------------------------------------------------------------------------

test("GET /download — Static Assets 바인딩이 없으면 안내 404", async () => {
  const { env } = setup();
  const answer = await call(env, "GET", "/download");
  assert.equal(answer.status, 404);
  assert.equal(answer.data.code, "missing");
  assert.match(answer.data.error, /github\.com\/deongdion\/ink/);
});

test("GET /download — zip 이 없으면 안내 404", async () => {
  const env = setup({ ASSETS: { fetch: async () => new Response("no", { status: 404 }) } }).env;
  const answer = await call(env, "GET", "/download");
  assert.equal(answer.status, 404);
  assert.equal(answer.data.code, "missing");
});

test("GET /download — ink.zip 을 application/zip 첨부로 내려준다", async () => {
  const bytes = readFileSync(ZIP);
  const asked = [];
  const env = setup({
    ASSETS: {
      fetch: async (request) => {
        asked.push(new URL(request.url).pathname);
        return new Response(bytes, { status: 200, headers: { "Content-Type": "application/zip" } });
      },
    },
  }).env;
  const answer = await call(env, "GET", "/download", { raw: true });
  assert.equal(answer.status, 200);
  assert.equal(answer.headers.get("Content-Type"), "application/zip");
  assert.equal(answer.headers.get("Content-Disposition"), 'attachment; filename="ink.zip"');
  assert.deepEqual(asked, ["/ink.zip"]);
  assert.ok(answer.buffer.equals(bytes));

  // zip 안에 manifest.json 이 맨 위에 있고 README.md 는 빠져 있다
  const names = answer.buffer.toString("latin1");
  assert.match(names, /manifest\.json/);
  assert.match(names, /background\.js/);
  assert.match(names, /connect\.js/);
  assert.ok(!/README\.md/.test(names));
});

// ---------------------------------------------------------------------------
// v0.4.0 — 디바이스 플로우: /start · /code · /poll · /pair/claim · refresh
// ---------------------------------------------------------------------------

function entry(overrides = {}) {
  return {
    schema: 1,
    captured: new Date().toISOString(),
    cookies: jar().cookies,
    blog: "myblog",
    nick: "지원",
    device: "chrome",
    ...overrides,
  };
}

async function begin(env, overrides = {}, ip = "10.0.0.1") {
  return call(env, "POST", "/start", { body: entry(overrides), headers: { "CF-Connecting-IP": ip } });
}

test("POST /start — 확장 등록: 세션 저장 + 확장 토큰 + 6자리 코드, 해시만 저장", async () => {
  const { env, db } = setup();
  const answer = await begin(env, {}, "10.0.1.1");
  assert.equal(answer.status, 200, JSON.stringify(answer.data));
  const data = answer.data;
  assert.equal(data.ok, true);
  assert.match(data.code, /^\d{6}$/);
  assert.ok(data.token.length >= 40);
  assert.equal(data.blog, "myblog");
  assert.equal(data.nick, "지원");
  assert.match(data.user, /^acct-[0-9a-f]{12}$/); // 블로그 아이디는 누구나 아니 계정 키로 쓰지 않는다
  assert.equal(data.device, "chrome");
  assert.equal(data.valid, true);
  assert.deepEqual(data.names, ["NID_AUT", "NID_SES"]);
  const span = Date.parse(data.expires) - Date.parse(data.created);
  assert.equal(span, 300000);
  assert.ok(!answer.text.includes("secretaut") && !answer.text.includes("secretses"));

  const tokens = db.prepare("SELECT * FROM tokens").all();
  assert.equal(tokens.length, 1);
  assert.equal(tokens[0].role, "extension");
  assert.equal(tokens[0].blog, "myblog");
  assert.equal(tokens[0].nick, "지원");
  assert.equal(tokens[0].hash, await hash(data.token));
  assert.ok(!JSON.stringify(tokens).includes(data.token));

  const sessions = db.prepare("SELECT * FROM sessions").all();
  assert.equal(sessions.length, 1);
  assert.equal(sessions[0].user, data.user);
  assert.equal(sessions[0].blog, "myblog");
  assert.equal(sessions[0].nick, "지원");
  assert.ok(!JSON.stringify(sessions).includes("secretaut"));
  assert.ok(!JSON.stringify(sessions).includes("secretses"));

  const codes = db.prepare("SELECT * FROM codes").all();
  assert.equal(codes.length, 1);
  assert.equal(codes[0].code, data.code);
  assert.equal(codes[0].blog, "myblog");
  assert.equal(codes[0].nick, "지원");
  assert.equal(codes[0].used, null);

  // 바로 GET /session 으로 읽힌다
  const read = await call(env, "GET", "/session", { token: data.token });
  assert.equal(read.status, 200);
  assert.equal(read.data.source, "cache");
  assert.equal(read.data.blog, "myblog");
  assert.equal(read.data.nick, "지원");
  assert.equal(read.data.state.cookies.find((c) => c.name === "NID_AUT").value, "secretaut");
});

test("POST /start — 블로그 아이디를 못 찾으면 무작위 내부 id + default 블로그", async () => {
  const { env, db } = setup();
  const answer = await begin(env, { blog: "", nick: "" }, "10.0.1.2");
  assert.equal(answer.status, 200, JSON.stringify(answer.data));
  assert.equal(answer.data.blog, "");
  assert.equal(answer.data.nick, "");
  assert.match(answer.data.user, /^acct-[0-9a-f]{12}$/);
  assert.notEqual(answer.data.user, "account2");
  const session = db.prepare("SELECT * FROM sessions").get();
  assert.equal(session.user, answer.data.user);
  assert.equal(session.blog, "default");
  const token = db.prepare("SELECT * FROM tokens").get();
  assert.equal(token.user, answer.data.user);
  assert.equal(token.blog, null);
});

test("POST /start — 남의 블로그 아이디를 적어도 그 계정에 붙지 못한다", async () => {
  const { env } = setup();
  const owner = await begin(env, {}, "10.0.8.1");
  const forged = jar().cookies.map((cookie) => ({ ...cookie, value: "forged" }));
  const thief = await begin(env, { cookies: forged }, "10.0.8.2");
  assert.equal(thief.status, 200);
  assert.notEqual(thief.data.user, owner.data.user);

  // 주인의 확장이 다시 전달해도 남의 토큰·코드로는 보이지 않는다
  await call(env, "PUT", "/session", { token: owner.data.token, body: { ...jar(), blog: "myblog" } });
  const agent = await call(env, "POST", "/pair/claim", { body: { code: thief.data.code }, headers: { "CF-Connecting-IP": "10.0.8.3" } });
  for (const token of [thief.data.token, agent.data.token]) {
    const read = await call(env, "GET", "/session?blog=myblog", { token });
    assert.ok(!read.text.includes("secretaut"));
  }
  const own = await call(env, "GET", "/session", { token: owner.data.token });
  assert.ok(own.text.includes("secretaut"));
});

test("POST /start — 같은 로그인을 가져온 브라우저는 쓰던 계정에 다시 붙는다", async () => {
  const { env } = setup();
  const first = await begin(env, {}, "10.0.8.4");
  const again = await begin(env, {}, "10.0.8.5");
  assert.equal(again.data.user, first.data.user);
});

test("GET /poll — 코드가 쓰이면 claimed, 새 코드를 만들면 다시 false", async () => {
  const { env } = setup();
  const begun = await begin(env, {}, "10.0.8.6");
  const look = async () => (await call(env, "GET", "/poll", { token: begun.data.token })).data.claimed;
  assert.equal(await look(), false);
  await call(env, "POST", "/pair/claim", { body: { code: begun.data.code }, headers: { "CF-Connecting-IP": "10.0.8.7" } });
  // 다른 사람이 코드를 만들어도 내 소식은 지워지지 않는다
  await begin(env, { blog: "other", cookies: jar().cookies.map((cookie) => ({ ...cookie, value: "else" })) }, "10.0.8.8");
  assert.equal(await look(), true);
  await call(env, "POST", "/code", { token: begun.data.token });
  assert.equal(await look(), false);
});

test("POST /stop — 세션을 지우고 그 계정의 토큰을 모두 폐기한다, 남의 것은 그대로", async () => {
  const { env, db } = setup();
  const begun = await begin(env, {}, "10.0.8.9");
  const other = await begin(env, { blog: "other", cookies: jar().cookies.map((cookie) => ({ ...cookie, value: "else" })) }, "10.0.8.10");
  const agent = await call(env, "POST", "/pair/claim", { body: { code: begun.data.code }, headers: { "CF-Connecting-IP": "10.0.8.11" } });
  assert.equal((await call(env, "POST", "/stop", { token: agent.data.token })).status, 403);
  assert.equal((await call(env, "POST", "/stop", {})).status, 401);

  assert.equal((await call(env, "POST", "/stop", { token: begun.data.token })).status, 200);
  for (const token of [begun.data.token, agent.data.token]) {
    assert.equal((await call(env, "GET", "/session", { token })).status, 401);
  }
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM sessions WHERE user = ?").get(begun.data.user).n, 0);
  assert.equal((await call(env, "GET", "/session", { token: other.data.token })).status, 200);
});

test("POST /start — 쿠키가 없거나 만료·부족하면 400", async () => {
  const { env, db } = setup();
  const none = await call(env, "POST", "/start", { body: entry({ cookies: [] }), headers: { "CF-Connecting-IP": "10.0.1.3" } });
  assert.equal(none.status, 400);
  assert.equal(none.data.code, "corrupt");

  const one = jar();
  one.cookies.pop();
  const absent = await call(env, "POST", "/start", { body: entry({ cookies: one.cookies }), headers: { "CF-Connecting-IP": "10.0.1.3" } });
  assert.equal(absent.status, 400);
  assert.match(absent.data.error, /NID_SES/);

  const old = jar();
  old.cookies[0].expirationDate = Math.floor(Date.now() / 1000) - 5;
  const expired = await call(env, "POST", "/start", { body: entry({ cookies: old.cookies }), headers: { "CF-Connecting-IP": "10.0.1.3" } });
  assert.equal(expired.status, 400);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM tokens").get().n, 0);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM sessions").get().n, 0);
});

test("POST /start — IP 당 1분 10회 제한(429)", async () => {
  const { env } = setup();
  const ip = "10.0.1.4";
  for (let i = 0; i < 10; i += 1) {
    const ok = await begin(env, {}, ip);
    assert.equal(ok.status, 200, JSON.stringify(ok.data));
  }
  const blocked = await begin(env, {}, ip);
  assert.equal(blocked.status, 429);
  assert.equal(blocked.data.code, "limit");
  const other = await begin(env, {}, "10.0.1.5");
  assert.equal(other.status, 200);
});

test("POST /code — 확장 토큰으로 새 6자리 코드, 에이전트 토큰은 403", async () => {
  const { env, db } = setup();
  const first = await begin(env, {}, "10.0.2.1");
  const ext = first.data.token;

  const renewed = await call(env, "POST", "/code", { token: ext });
  assert.equal(renewed.status, 200, JSON.stringify(renewed.data));
  assert.match(renewed.data.code, /^\d{6}$/);
  assert.equal(renewed.data.blog, "myblog");
  assert.equal(renewed.data.nick, "지원");
  assert.equal(renewed.data.user, first.data.user);
  const span = Date.parse(renewed.data.expires) - Date.parse(renewed.data.created);
  assert.equal(span, 300000);

  // 이전 코드는 정리되고 새 코드만 남는다
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM codes").get().n, 1);

  // 에이전트가 새 코드를 클레임 → 별도 에이전트 토큰
  const claimed = await call(env, "POST", "/pair/claim", { body: { code: renewed.data.code, device: "agent" }, headers: { "CF-Connecting-IP": "10.0.2.9" } });
  assert.equal(claimed.status, 200, JSON.stringify(claimed.data));
  assert.equal(claimed.data.role, "agent");
  assert.equal(claimed.data.blog, "myblog");
  assert.equal(claimed.data.nick, "지원");
  assert.equal(claimed.data.user, first.data.user);
  assert.equal(claimed.data.device, "agent");
  assert.notEqual(claimed.data.token, ext);

  // 에이전트 토큰으로는 /code 403
  const denied = await call(env, "POST", "/code", { token: claimed.data.token });
  assert.equal(denied.status, 403);
  assert.equal(denied.data.code, "forbidden");
  // 토큰 없음 401
  const none = await call(env, "POST", "/code", {});
  assert.equal(none.status, 401);
  // 폐기된 확장 토큰 401
  await call(env, "DELETE", `/tokens/${db.prepare("SELECT id FROM tokens WHERE role = 'extension'").get().id}`, { admin: ADMIN });
  const revoked = await call(env, "POST", "/code", { token: ext });
  assert.equal(revoked.status, 401);
});

test("POST /pair/claim — 확장이 만든 코드: 미사용 400 · 만료 400 · 재사용 400 · 없는 코드 400", async () => {
  const { env, db } = setup();
  const begun = await begin(env, {}, "10.0.2.2");
  const code = begun.data.code;

  const wrong = await call(env, "POST", "/pair/claim", { body: { code: "000000" }, headers: { "CF-Connecting-IP": "10.0.2.21" } });
  assert.equal(wrong.status, 400);
  assert.equal(wrong.data.code, "pair");

  const claimed = await call(env, "POST", "/pair/claim", { body: { code }, headers: { "CF-Connecting-IP": "10.0.2.22" } });
  assert.equal(claimed.status, 200, JSON.stringify(claimed.data));
  assert.equal(claimed.data.role, "agent");
  assert.equal(claimed.data.blog, "myblog");
  assert.equal(claimed.data.nick, "지원");
  assert.equal(claimed.data.device, "chrome"); // 기기 이름을 안 넘기면 확장이 알려 준 기기 이름을 쓴다
  assert.ok(db.prepare("SELECT used FROM codes WHERE code = ?").get(code).used);

  const replay = await call(env, "POST", "/pair/claim", { body: { code }, headers: { "CF-Connecting-IP": "10.0.2.23" } });
  assert.equal(replay.status, 400);
  assert.equal(replay.data.code, "pair");

  // 만료
  const later = await call(env, "POST", "/code", { token: begun.data.token });
  db.prepare("UPDATE codes SET expires = ? WHERE code = ?").run(new Date(Date.now() - 1000).toISOString(), later.data.code);
  const late = await call(env, "POST", "/pair/claim", { body: { code: later.data.code }, headers: { "CF-Connecting-IP": "10.0.2.24" } });
  assert.equal(late.status, 400);
  assert.equal(late.data.code, "pair");

  // 잘못된 모양
  const shape = await call(env, "POST", "/pair/claim", { body: { code: "abc" }, headers: { "CF-Connecting-IP": "10.0.2.25" } });
  assert.equal(shape.status, 400);
});

test("POST /pair — user 는 선택 사항(비워도 무작위 계정으로 코드 발급)", async () => {
  const { env } = setup();
  const answer = await call(env, "POST", "/pair", { admin: ADMIN, body: { device: "chrome" } });
  assert.equal(answer.status, 200, JSON.stringify(answer.data));
  assert.match(answer.data.code, /^\d{6}$/);
  assert.match(answer.data.user, /^acct-[0-9a-f]{12}$/);
  assert.equal(answer.data.device, "chrome");
  assert.equal(answer.data.blog, "");
  assert.equal(answer.data.nick, "");

  const claimed = await call(env, "POST", "/pair/claim", { body: { code: answer.data.code }, headers: { "CF-Connecting-IP": "10.0.3.1" } });
  assert.equal(claimed.status, 200, JSON.stringify(claimed.data));
  assert.equal(claimed.data.user, answer.data.user);
  assert.equal(claimed.data.blog, "");
  assert.equal(claimed.data.nick, "");
});

test("GET /tokens — 실제 감지된 blog·nick·role 이 보인다", async () => {
  const { env } = setup();
  const begun = await begin(env, {}, "10.0.3.2");
  await call(env, "POST", "/pair/claim", { body: { code: begun.data.code, device: "agent" }, headers: { "CF-Connecting-IP": "10.0.3.3" } });

  const listed = await call(env, "GET", "/tokens", { admin: ADMIN });
  assert.equal(listed.status, 200);
  assert.equal(listed.data.tokens.length, 2);
  const roles = listed.data.tokens.map((row) => row.role).sort();
  assert.deepEqual(roles, ["agent", "extension"]);
  for (const row of listed.data.tokens) {
    assert.equal(row.user, begun.data.user);
    assert.equal(row.blog, "myblog");
    assert.equal(row.nick, "지원");
    assert.ok(!("hash" in row));
  }
  assert.ok(!listed.text.includes(begun.data.token));
});

test("PUT /session — blog·nick 갱신이 토큰 목록에도 남고 want 를 비운다", async () => {
  const { env, db } = setup();
  const begun = await begin(env, {}, "10.0.3.4");
  db.prepare("UPDATE users SET want = ? WHERE id = ?").run(new Date().toISOString(), begun.data.user);
  const put = await call(env, "PUT", "/session", {
    token: begun.data.token,
    body: { ...jar(), blog: "myblog", nick: "새닉" },
  });
  assert.equal(put.status, 200, JSON.stringify(put.data));
  assert.equal(put.data.nick, "새닉");
  const row = db.prepare("SELECT blog, nick FROM tokens WHERE role = 'extension'").get();
  assert.equal(row.blog, "myblog");
  assert.equal(row.nick, "새닉");
  assert.equal(db.prepare("SELECT want FROM users WHERE id = ?").get(begun.data.user).want, null);
  const session = db.prepare("SELECT nick FROM sessions WHERE user = ?").get(begun.data.user);
  assert.equal(session.nick, "새닉");
});

test("GET /poll — 확장 토큰만 want 를 본다 · 에이전트 토큰 403 · 없음 401", async () => {
  const { env } = setup();
  const begun = await begin(env, {}, "10.0.4.1");
  const claimed = await call(env, "POST", "/pair/claim", { body: { code: begun.data.code, device: "agent" }, headers: { "CF-Connecting-IP": "10.0.4.2" } });

  const quiet = await call(env, "GET", "/poll", { token: begun.data.token });
  assert.equal(quiet.status, 200);
  assert.deepEqual(quiet.data, { ok: true, want: false, claimed: true });

  const agent = await call(env, "GET", "/poll", { token: claimed.data.token });
  assert.equal(agent.status, 403);
  const none = await call(env, "GET", "/poll", {});
  assert.equal(none.status, 401);
});

test("GET /session?refresh=1 — 확장이 그 사이 올리면 source live 로 최신 쿠키", async () => {
  const { env } = setup({ REFRESH_WAIT_MS: 2000, REFRESH_TICK_MS: 40 });
  const begun = await begin(env, {}, "10.0.5.1");
  const claimed = await call(env, "POST", "/pair/claim", { body: { code: begun.data.code, device: "agent" }, headers: { "CF-Connecting-IP": "10.0.5.2" } });
  const agent = claimed.data.token;
  const ext = begun.data.token;

  const pending = call(env, "GET", "/session?refresh=1", { token: agent });
  await new Promise((resolve) => setTimeout(resolve, 150));

  // 에이전트의 refresh 요청이 want 를 세운다 — 확장의 /poll 이 본다
  const polled = await call(env, "GET", "/poll", { token: ext });
  assert.equal(polled.data.want, true);

  // 확장이 최신 쿠키를 올린다
  const fresh = jar();
  fresh.cookies[0].value = "liveaut";
  fresh.cookies[1].value = "liveses";
  const put = await call(env, "PUT", "/session", { token: ext, body: { ...fresh, blog: "myblog", nick: "지원" } });
  assert.equal(put.status, 200);

  const answer = await pending;
  assert.equal(answer.status, 200, JSON.stringify(answer.data));
  assert.equal(answer.data.source, "live");
  assert.equal(answer.data.blog, "myblog");
  assert.equal(answer.data.state.cookies.find((c) => c.name === "NID_AUT").value, "liveaut");
  assert.equal(answer.data.state.cookies.find((c) => c.name === "NID_SES").value, "liveses");
  assert.ok(answer.text.includes("liveses")); // 응답에는 토큰이 아니라 복호화한 세션이 실린다
  assert.ok(!answer.text.includes(ext));

  const after = await call(env, "GET", "/poll", { token: ext });
  assert.equal(after.data.want, false);
});

test("GET /session?refresh=1 — 확장이 응답 안 하면 캐시로 폴백(source cache), 에러 아님", async () => {
  const { env } = setup({ REFRESH_WAIT_MS: 200, REFRESH_TICK_MS: 30 });
  const begun = await begin(env, {}, "10.0.6.1");
  const claimed = await call(env, "POST", "/pair/claim", { body: { code: begun.data.code, device: "agent" }, headers: { "CF-Connecting-IP": "10.0.6.2" } });

  const answer = await call(env, "GET", "/session?refresh=1", { token: claimed.data.token });
  assert.equal(answer.status, 200, JSON.stringify(answer.data));
  assert.equal(answer.data.source, "cache");
  assert.equal(answer.data.blog, "myblog");
  assert.equal(answer.data.state.cookies.find((c) => c.name === "NID_AUT").value, "secretaut");

  // want 는 확장이 나중에 깨어날 때까지 남아 있다고 알려 준다
  const polled = await call(env, "GET", "/poll", { token: begun.data.token });
  assert.equal(polled.data.want, true);

  // 확장이 깨어나 올리면 비워진다
  await call(env, "PUT", "/session", { token: begun.data.token, body: { ...jar(), blog: "myblog", nick: "지원" } });
  const cleared = await call(env, "GET", "/poll", { token: begun.data.token });
  assert.equal(cleared.data.want, false);
});

test("GET /session?refresh=1 — 저장된 세션이 하나도 없을 때만 404", async () => {
  const { env, db } = setup({ REFRESH_WAIT_MS: 100, REFRESH_TICK_MS: 20 });
  const issued = await issue(env, { user: "nobody", device: "agent" });
  const answer = await call(env, "GET", "/session?refresh=1", { token: issued.token });
  assert.equal(answer.status, 404);
  assert.equal(answer.data.code, "missing");
  assert.ok(db.prepare("SELECT want FROM users WHERE id = ?").get("nobody").want);
});

test("관리자 토큰으로 남의 세션을 읽는 경로(GET /session?user=)는 없다", async () => {
  const { env } = setup();
  const begun = await begin(env, {}, "10.0.7.1");
  const admin = await call(env, "GET", "/session?user=myblog", { admin: ADMIN });
  assert.equal(admin.status, 401);
  assert.equal(admin.data.code, "denied");
  assert.ok(!admin.text.includes("secretaut"));

  // 다른 계정의 기기 토큰도 user= 를 넘겨도 자기 것만 본다
  const other = await call(env, "POST", "/tokens", { admin: ADMIN, body: { user: "second", device: "agent" } });
  const peek = await call(env, "GET", "/session?user=myblog", { token: other.data.token });
  assert.equal(peek.status, 404);
  assert.ok(!peek.text.includes("secretaut"));
  const own = await call(env, "GET", "/session", { token: begun.data.token });
  assert.equal(own.status, 200);
});

test("스키마 — users.want · sessions.nick · tokens(role, blog, nick) · codes(blog, nick)", () => {
  const { db } = setup();
  const users = db.prepare("PRAGMA table_info(users)").all().map((row) => row.name);
  assert.deepEqual(users.sort(), ["created", "id", "label", "want"]);
  const sessions = db.prepare("PRAGMA table_info(sessions)").all().map((row) => row.name);
  assert.ok(sessions.includes("nick"));
  const codes = db.prepare("PRAGMA table_info(codes)").all().map((row) => row.name);
  assert.deepEqual(codes.sort(), ["blog", "code", "device", "expires", "nick", "used", "user"]);
});
