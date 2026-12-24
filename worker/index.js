// ink — Cloudflare Worker + D1 세션 수신기 (https://ink.bloub.app)
//
// Cloudflare 무료 티어(Worker + D1 + Static Assets)만 쓴다. 외부 의존성 없음.
//
// 바인딩
//   DB     D1 데이터베이스 (schema.sql)
//   ASSETS Static Assets (public/ink.zip) — GET /download
// 시크릿
//   ADMIN  관리자 Bearer 토큰 (POST/GET/DELETE /tokens, POST /pair)
//   KEY    AES-GCM 32바이트 base64 키 — 세션 blob 암호화
//
// 원칙
//   * 기기 토큰은 만료가 없다 — DELETE /tokens/:id 로 폐기하기 전까지 계속 쓴다.
//   * 6자리 페어링 코드만 5분 TTL · 1회용이다.
//   * 쿠키는 NID_AUT · NID_SES 만 골라 AES-GCM 으로 암호화해 저장하고 평문을 응답·로그에 남기지 않는다.
//   * 기기 토큰은 SHA-256 해시만 D1 에 저장하고, 비교는 상수 시간으로 한다.
//   * 관리자 토큰으로 남의 세션을 읽는 경로(GET /session?user=)는 두지 않는다.
//     세션은 그 계정의 기기 토큰(Bearer)으로만 읽는다.
//   * /start 는 인증이 없으므로 요청에 적힌 blog 를 계정으로 믿지 않는다. 블로그 아이디는 누구나 안다.
//     저장된 세션과 같은 NID_AUT 를 가져온 브라우저만 그 계정에 다시 붙고, 나머지는 새 계정이 된다.

const COOKIES = ["NID_AUT", "NID_SES"];
const DOMAINS = [".naver.com", "naver.com"];
const PAIR = 300000; // 5분
const BODY = 8192; // 요청 본문 최대 바이트
const WINDOW = 60000; // rate-limit 창
const MAXTRY = 10; // /pair/claim — 창 안에서 실패 허용 횟수
const START = 10; // /start — 창 안에서 허용 횟수(IP 당)
const WAIT = 8000; // /session?refresh=1 최대 대기
const TICK = 1000; // refresh 확인 간격
const FALLBACK = "https://github.com/deongdion/ink/archive/refs/heads/main.zip";
const NAME = /^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$/;

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, content-type",
  "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
  "Access-Control-Max-Age": "600",
};

const encoder = new TextEncoder();
const decoder = new TextDecoder();
const misses = new Map();

class Fault extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// ---------------------------------------------------------------------------
// 잡동사니
// ---------------------------------------------------------------------------

function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      ...CORS,
      ...extra,
    },
  });
}

function fail(status, code, error) {
  return json({ ok: false, code, error }, status);
}

function bearer(request) {
  const header = String(request.headers.get("Authorization") || "").trim();
  const [scheme, ...rest] = header.split(/\s+/);
  if (!scheme || scheme.toLowerCase() !== "bearer") return "";
  return rest.join(" ").trim();
}

function stamp(moment = Date.now()) {
  return new Date(moment).toISOString();
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function hex(buffer) {
  return [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function digest(value) {
  const data = typeof value === "string" ? encoder.encode(value) : value;
  return new Uint8Array(await crypto.subtle.digest("SHA-256", data));
}

async function hash(value) {
  return hex(await digest(value));
}

// 상수 시간 비교 — 양쪽을 SHA-256 으로 접어 같은 길이로 만든 뒤 XOR 누적.
async function same(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) return false;
  const left = await digest(a);
  const right = await digest(b);
  let diff = 0;
  for (let i = 0; i < left.length; i += 1) diff |= left[i] ^ right[i];
  return diff === 0;
}

function bytes(count) {
  const out = new Uint8Array(count);
  crypto.getRandomValues(out);
  return out;
}

function b64(array) {
  const data = array instanceof Uint8Array ? array : new Uint8Array(array);
  let out = "";
  for (let i = 0; i < data.length; i += 0x8000) out += String.fromCharCode(...data.subarray(i, i + 0x8000));
  return btoa(out);
}

function unb64(value) {
  const raw = atob(value);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
  return out;
}

function u64(array) {
  return b64(array).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function token() {
  return u64(bytes(32));
}

function code() {
  const span = 1000000;
  const cap = Math.floor(0x100000000 / span) * span;
  const view = new Uint32Array(1);
  for (;;) {
    crypto.getRandomValues(view);
    if (view[0] < cap) return String(view[0] % span).padStart(6, "0");
  }
}

function name(value) {
  if (typeof value !== "string") return "";
  const text = value.trim();
  return NAME.test(text) ? text : "";
}

// 닉네임은 한글·기호가 올 수 있다 — 제어문자만 걷어내고 64자로 자른다.
function nick(value) {
  if (typeof value !== "string") return "";
  return value.replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, 64);
}

// 계정 키 — 관리자가 정한 이름이 있으면 그것, 없으면 무작위 내부 id(acct-…).
function account(asked) {
  return asked || "acct-" + hex(bytes(6));
}

// 이 브라우저가 전에 쓰던 계정 — 저장된 NID_AUT 와 같은 값을 가져왔을 때만 돌려준다.
async function known(env, blog, cookies) {
  if (!blog) return "";
  const brought = cookies.find((cookie) => cookie.name === "NID_AUT").value;
  const rows = (await env.DB.prepare(
    "SELECT user, blob, iv FROM sessions WHERE blog = ? ORDER BY updated DESC LIMIT 5"
  ).bind(blog).all()).results || [];
  for (const row of rows) {
    try {
      const kept = JSON.parse(await open(row.blob, row.iv, env)).cookies.find((cookie) => cookie.name === "NID_AUT");
      if (kept && (await same(kept.value, brought))) return row.user;
    } catch (error) {
      // 읽을 수 없는 세션은 증거가 되지 않는다
    }
  }
  return "";
}

async function aes(env) {
  const key = unb64(String(env.KEY || ""));
  if (key.length !== 32) throw new Error("KEY must be 32 bytes base64");
  return crypto.subtle.importKey("raw", key, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
}

async function seal(text, env) {
  const key = await aes(env);
  const iv = bytes(12);
  const out = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, encoder.encode(text));
  return { blob: b64(new Uint8Array(out)), iv: b64(iv) };
}

async function open(blob, iv, env) {
  const key = await aes(env);
  const out = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(iv) }, key, unb64(blob));
  return decoder.decode(out);
}

// ---------------------------------------------------------------------------
// 요청 · 쿠키
// ---------------------------------------------------------------------------

async function payload(request) {
  const declared = Number(request.headers.get("Content-Length"));
  if (Number.isFinite(declared) && declared > BODY) {
    throw new Fault(413, "corrupt", `본문이 너무 큽니다(최대 ${BODY}바이트)`);
  }
  const raw = await request.text();
  if (encoder.encode(raw).length > BODY) {
    throw new Fault(413, "corrupt", `본문이 너무 큽니다(최대 ${BODY}바이트)`);
  }
  if (!raw.trim()) throw new Fault(400, "corrupt", "본문이 비었습니다");
  try {
    const body = JSON.parse(raw);
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      throw new Fault(400, "corrupt", "본문이 JSON 객체가 아닙니다");
    }
    return body;
  } catch (error) {
    if (error instanceof Fault) throw error;
    throw new Fault(400, "corrupt", "본문 JSON 을 읽지 못했습니다");
  }
}

// NID_AUT · NID_SES 만 골라 Playwright 모양으로 정규화한다. 나머지 쿠키는 버린다.
function pick(items, moment = Date.now() / 1000) {
  if (!Array.isArray(items)) return null;
  const out = [];
  const seen = new Set();
  for (const item of items) {
    if (!item || typeof item !== "object") continue;
    const cookie = String(item.name || "");
    if (!COOKIES.includes(cookie) || seen.has(cookie)) continue;
    const value = item.value;
    if (typeof value !== "string" || !value || value.length > 4096) continue;
    const domain = String(item.domain || "").toLowerCase();
    if (!DOMAINS.includes(domain)) continue;
    if (String(item.path || "/") !== "/") continue;
    let expires = -1;
    if (!item.session) {
      const until = item.expirationDate ?? item.expires;
      if (until !== undefined && until !== null) {
        if (typeof until !== "number" || !Number.isFinite(until)) continue;
        if (until <= moment) continue; // 만료된 쿠키는 버린다
        expires = Math.floor(until);
      }
    }
    seen.add(cookie);
    out.push({ name: cookie, value, domain, path: "/", expires, httpOnly: true, secure: true });
  }
  return out;
}

function brief(cookies) {
  let soonest = null;
  for (const item of cookies) {
    if (item.expires > 0 && (soonest === null || item.expires < soonest)) soonest = item.expires;
  }
  return {
    valid: COOKIES.every((item) => cookies.some((cookie) => cookie.name === item)),
    names: cookies.map((item) => item.name).sort(),
    expires: soonest ? stamp(soonest * 1000) : null,
  };
}

// ---------------------------------------------------------------------------
// 인증 · 제한
// ---------------------------------------------------------------------------

async function guard(request, env) {
  const value = bearer(request);
  const admin = String(env.ADMIN || "");
  if (!value || !admin || !(await same(value, admin))) {
    throw new Fault(401, "denied", "관리자 토큰이 필요합니다");
  }
}

async function allow(request, env) {
  const value = bearer(request);
  if (!value) throw new Fault(401, "denied", "기기 토큰이 필요합니다");
  const fingerprint = await hash(value);
  const row = await env.DB.prepare(
    "SELECT id, user, device, hash, role, blog, nick, created, used, revoked FROM tokens WHERE hash = ?"
  ).bind(fingerprint).first();
  if (!row || !(await same(fingerprint, row.hash))) {
    throw new Fault(401, "denied", "기기 토큰이 맞지 않습니다");
  }
  if (row.revoked) throw new Fault(401, "denied", "폐기된 토큰입니다");
  return row;
}

function address(request) {
  return String(request.headers.get("CF-Connecting-IP") || "local");
}

function count(key, moment) {
  const entry = misses.get(key);
  if (!entry || moment - entry.start > WINDOW) return 0;
  return entry.fail;
}

function miss(key, moment) {
  const entry = misses.get(key);
  if (!entry || moment - entry.start > WINDOW) misses.set(key, { start: moment, fail: 1 });
  else entry.fail += 1;
}

function clear(key) {
  misses.delete(key);
}

async function user(env, id, label, moment) {
  await env.DB.prepare(
    "INSERT INTO users (id, label, created) VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING"
  ).bind(id, label, moment).run();
}

// 6자리 코드 한 장 — 만료된 코드와 이 계정의 이전 코드는 치우고 겹치지 않게 다시 뽑는다.
// 남의 쓴 코드는 만료까지 둔다. 그 확장이 /poll 로 "에이전트가 붙었다"를 알아야 한다.
async function mint(env, who, device, blog, at, moment) {
  await env.DB.prepare("DELETE FROM codes WHERE expires <= ? OR user = ?")
    .bind(stamp(moment), who).run();
  const until = stamp(moment + PAIR);
  for (let i = 0; i < 8; i += 1) {
    const digits = code();
    try {
      await env.DB.prepare(
        "INSERT INTO codes (code, user, device, blog, nick, expires, used) VALUES (?, ?, ?, ?, ?, ?, NULL)"
      ).bind(digits, who, device, blog || null, at || "", until).run();
      return { digits, until };
    } catch (error) {
      // 같은 6자리가 이미 있으면 다시 뽑는다
    }
  }
  throw new Fault(503, "failed", "페어링 코드를 만들지 못했습니다 — 다시 시도해 주세요");
}

// 기기 토큰 — 원문은 지금 한 번만 돌려주고 D1 에는 해시만 남긴다.
async function mintoken(env, who, device, role, blog, at, moment) {
  const secret = token();
  const id = hex(bytes(8));
  await env.DB.prepare(
    "INSERT INTO tokens (id, user, device, hash, role, blog, nick, created, used, revoked) " +
      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)"
  ).bind(id, who, device, await hash(secret), role, blog || null, at || "", stamp(moment)).run();
  return { id, token: secret };
}

// 같은 계정·블로그의 세션을 덮어쓴다.
async function save(env, who, blog, device, at, cookies, moment) {
  const info = brief(cookies);
  const sealed = await seal(JSON.stringify({ cookies, origins: [] }), env);
  const updated = stamp(moment);
  await env.DB.prepare(
    "INSERT INTO sessions (user, blog, device, nick, blob, iv, valid, names, expires, updated) " +
      "VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?) " +
      "ON CONFLICT(user, blog) DO UPDATE SET device = excluded.device, " +
      "nick = CASE WHEN excluded.nick != '' THEN excluded.nick ELSE sessions.nick END, " +
      "blob = excluded.blob, iv = excluded.iv, valid = excluded.valid, " +
      "names = excluded.names, expires = excluded.expires, updated = excluded.updated"
  ).bind(who, blog, device, at, sealed.blob, sealed.iv, info.names.join(","), info.expires, updated).run();
  return { info, updated };
}

// ---------------------------------------------------------------------------
// 확장 — 연결(/start) · 새 코드(/code) · 동기화 요청과 코드 사용 확인(/poll) · 연결 해제(/stop)
// ---------------------------------------------------------------------------

async function start(request, env) {
  const ip = "start:" + address(request);
  const moment = Date.now();
  if (count(ip, moment) >= START) {
    throw new Fault(429, "limit", "시도가 너무 많습니다 — 잠시 뒤 다시 시도해 주세요");
  }
  miss(ip, moment);
  const body = await payload(request);
  const cookies = pick(body.cookies, moment / 1000);
  if (!cookies) throw new Fault(400, "corrupt", "cookies 목록이 필요합니다");
  const absent = COOKIES.filter((item) => !cookies.some((cookie) => cookie.name === item));
  if (absent.length) throw new Fault(400, "corrupt", `로그인 쿠키가 빠졌습니다: ${absent.join(", ")}`);
  const what = body.device === undefined ? "chrome" : name(body.device);
  if (!what) throw new Fault(400, "corrupt", "device 값이 올바르지 않습니다");
  const asked = name(body.blog);
  const who = (await known(env, asked, cookies)) || account("");
  const book = asked || "default";
  const at = nick(body.nick);
  await user(env, who, at || who, stamp(moment));
  const { info, updated } = await save(env, who, book, what, at, cookies, moment);
  const issued = await mintoken(env, who, what, "extension", asked, at, moment);
  const pair = await mint(env, who, what, asked, at, moment);
  return json({
    ok: true,
    token: issued.token,
    code: pair.digits,
    blog: asked || "",
    nick: at,
    user: who,
    device: what,
    created: updated,
    expires: pair.until,
    saved: updated,
    valid: info.valid,
    names: info.names,
    loginExpires: info.expires,
  });
}

async function reissue(request, env) {
  const who = await allow(request, env);
  if (who.role !== "extension") {
    throw new Fault(403, "forbidden", "확장 토큰만 새 코드를 발급할 수 있습니다");
  }
  await touch(env, who);
  const moment = Date.now();
  const book = name(who.blog);
  const at = nick(who.nick || "");
  const pair = await mint(env, who.user, who.device, book || null, at, moment);
  return json({
    ok: true,
    code: pair.digits,
    blog: book || "",
    nick: at,
    user: who.user,
    device: who.device,
    created: stamp(moment),
    expires: pair.until,
  });
}

async function poll(request, env) {
  const who = await allow(request, env);
  if (who.role !== "extension") {
    throw new Fault(403, "forbidden", "확장 토큰만 동기화 요청을 볼 수 있습니다");
  }
  const row = await env.DB.prepare("SELECT want FROM users WHERE id = ?").bind(who.user).first();
  const last = await env.DB.prepare("SELECT used FROM codes WHERE user = ?").bind(who.user).first();
  return json({ ok: true, want: Boolean(row && row.want), claimed: Boolean(last && last.used) });
}

// 사용자가 연결을 해제했다 — 이 계정의 세션·코드를 지우고 확장·에이전트 토큰을 모두 폐기한다.
async function stop(request, env) {
  const who = await allow(request, env);
  if (who.role !== "extension") {
    throw new Fault(403, "forbidden", "확장 토큰만 연결을 해제할 수 있습니다");
  }
  await env.DB.prepare("DELETE FROM sessions WHERE user = ?").bind(who.user).run();
  await env.DB.prepare("DELETE FROM codes WHERE user = ?").bind(who.user).run();
  await env.DB.prepare("UPDATE users SET want = NULL WHERE id = ?").bind(who.user).run();
  await env.DB.prepare("UPDATE tokens SET revoked = ? WHERE user = ? AND revoked IS NULL")
    .bind(stamp(), who.user).run();
  return json({ ok: true });
}

// ---------------------------------------------------------------------------
// 관리자 — 토큰 · 페어링 코드 (하위 호환)
// ---------------------------------------------------------------------------

async function issue(request, env) {
  await guard(request, env);
  const body = await payload(request);
  const who = name(body.user);
  if (!who) throw new Fault(400, "corrupt", "user 가 필요합니다(영문·숫자·._@- 1~64자)");
  const what = body.device === undefined ? "default" : name(body.device);
  if (!what) throw new Fault(400, "corrupt", "device 값이 올바르지 않습니다");
  const role = body.role === "extension" ? "extension" : "agent";
  const book = name(body.blog);
  const at = nick(body.nick);
  const label = typeof body.label === "string" ? body.label.slice(0, 128) : (at || who);
  const moment = Date.now();
  const created = stamp(moment);
  await user(env, who, label, created);
  const issued = await mintoken(env, who, what, role, book, at, moment);
  return json({
    ok: true,
    id: issued.id,
    user: who,
    device: what,
    role,
    blog: book || "",
    nick: at,
    created,
    token: issued.token,
  });
}

async function listing(request, env, query) {
  await guard(request, env);
  const who = query.get("user");
  const statement = who
    ? env.DB.prepare(
        "SELECT id, user, device, role, blog, nick, created, used, revoked FROM tokens WHERE user = ? ORDER BY created DESC"
      ).bind(who)
    : env.DB.prepare(
        "SELECT id, user, device, role, blog, nick, created, used, revoked FROM tokens ORDER BY created DESC"
      );
  const rows = (await statement.all()).results || [];
  return json({ ok: true, tokens: rows });
}

async function revoke(request, env, id) {
  await guard(request, env);
  if (!id) throw new Fault(404, "unknown", "없는 토큰입니다");
  const row = await env.DB.prepare("SELECT id, revoked FROM tokens WHERE id = ?").bind(id).first();
  if (!row) throw new Fault(404, "unknown", "없는 토큰입니다");
  if (row.revoked) return json({ ok: true, id, revoked: row.revoked, already: true });
  const moment = stamp();
  await env.DB.prepare("UPDATE tokens SET revoked = ? WHERE id = ? AND revoked IS NULL")
    .bind(moment, id).run();
  return json({ ok: true, id, revoked: moment });
}

async function pair(request, env) {
  await guard(request, env);
  const body = await payload(request);
  const asked = name(body.user);
  const who = account(asked);
  const what = body.device === undefined ? "default" : name(body.device);
  if (!what) throw new Fault(400, "corrupt", "device 값이 올바르지 않습니다");
  const book = name(body.blog);
  const at = nick(body.nick);
  const label = typeof body.label === "string" ? body.label.slice(0, 128) : (at || who);
  const moment = Date.now();
  await user(env, who, label, stamp(moment));
  const code = await mint(env, who, what, book || null, at, moment);
  return json({
    ok: true,
    code: code.digits,
    user: who,
    device: what,
    blog: book || "",
    nick: at,
    created: stamp(moment),
    expires: code.until,
  });
}

async function claim(request, env) {
  const ip = address(request);
  const moment = Date.now();
  if (count(ip, moment) >= MAXTRY) {
    throw new Fault(429, "limit", "시도가 너무 많습니다 — 잠시 뒤 다시 시도해 주세요");
  }
  const body = await payload(request);
  const digits = String(body.code ?? "").trim();
  if (!/^\d{6}$/.test(digits)) {
    miss(ip, moment);
    throw new Fault(400, "pair", "6자리 숫자 코드를 입력해 주세요");
  }
  const now = stamp(moment);
  const row = await env.DB.prepare(
    "SELECT code, user, device, blog, nick, expires, used FROM codes WHERE code = ?"
  ).bind(digits).first();
  if (!row || row.used || row.expires <= now) {
    miss(ip, moment);
    throw new Fault(400, "pair", "코드가 맞지 않거나 만료됐어요 — 새 코드를 받아 주세요");
  }
  // 1회 소진 — 조건부 UPDATE 로 동시에 들어온 두 요청 중 하나만 이긴다.
  const used = await env.DB.prepare(
    "UPDATE codes SET used = ? WHERE code = ? AND used IS NULL AND expires > ?"
  ).bind(now, digits, now).run();
  if (!used.meta || used.meta.changes !== 1) {
    miss(ip, moment);
    throw new Fault(400, "pair", "코드가 맞지 않거나 만료됐어요 — 새 코드를 받아 주세요");
  }
  clear(ip);
  let what = row.device;
  if (body.device !== undefined) {
    what = name(body.device);
    if (!what) throw new Fault(400, "corrupt", "device 값이 올바르지 않습니다");
  }
  await user(env, row.user, nick(row.nick || "") || row.user, now);
  const issued = await mintoken(env, row.user, what, "agent", row.blog, row.nick || "", moment);
  return json({
    ok: true,
    id: issued.id,
    token: issued.token,
    user: row.user,
    device: what,
    role: "agent",
    blog: row.blog || "",
    nick: row.nick || "",
    created: now,
  });
}

// ---------------------------------------------------------------------------
// 세션 — 기기 토큰 인증
// ---------------------------------------------------------------------------

async function touch(env, who) {
  await env.DB.prepare("UPDATE tokens SET used = ? WHERE id = ?").bind(stamp(), who.id).run();
}

async function store(request, env, query, who) {
  const body = await payload(request);
  if (body.schema !== undefined && body.schema !== 1) {
    throw new Fault(400, "corrupt", "schema 는 1 이어야 합니다");
  }
  const cookies = pick(body.cookies, Date.now() / 1000);
  if (!cookies) throw new Fault(400, "corrupt", "cookies 목록이 필요합니다");
  const absent = COOKIES.filter((item) => !cookies.some((cookie) => cookie.name === item));
  if (absent.length) {
    throw new Fault(400, "corrupt", `로그인 쿠키가 빠졌습니다: ${absent.join(", ")}`);
  }
  const asked = body.blog !== undefined && body.blog !== null && body.blog !== ""
    ? body.blog
    : query.get("blog");
  const blog = asked === null || asked === undefined || asked === "" ? "default" : name(asked);
  if (!blog) throw new Fault(400, "corrupt", "blog 값이 올바르지 않습니다");
  const at = nick(body.nick);
  const moment = Date.now();
  const { info, updated } = await save(env, who.user, blog, who.device, at, cookies, moment);
  // 확장이 새로 감지한 blog/nick 을 알려 왔으면 토큰 목록에도 남긴다.
  if (body.blog !== undefined) {
    const seen = name(body.blog);
    if (seen) await env.DB.prepare("UPDATE tokens SET blog = ? WHERE id = ?").bind(seen, who.id).run();
  }
  if (body.nick !== undefined) {
    await env.DB.prepare("UPDATE tokens SET nick = ? WHERE id = ?").bind(at, who.id).run();
  }
  // 강제 동기화 요청은 이 전달로 끝났다.
  await env.DB.prepare("UPDATE users SET want = NULL WHERE id = ?").bind(who.user).run();
  return json({
    ok: true,
    saved: updated,
    blog,
    nick: at,
    valid: info.valid,
    names: info.names,
    expires: info.expires,
  });
}

async function read(request, env, query, who) {
  const blog = query.get("blog");
  const meta = query.get("meta") === "1" || query.get("meta") === "true";
  const refresh = query.get("refresh") === "1" || query.get("refresh") === "true";
  let source = "cache";
  if (refresh) {
    const want = stamp();
    await env.DB.prepare("UPDATE users SET want = ? WHERE id = ?").bind(want, who.user).run();
    const total = Number(env.REFRESH_WAIT_MS) > 0 ? Number(env.REFRESH_WAIT_MS) : WAIT;
    const tick = Number(env.REFRESH_TICK_MS) > 0 ? Number(env.REFRESH_TICK_MS) : TICK;
    const until = Date.now() + total;
    while (Date.now() < until) {
      await wait(tick);
      const state = await env.DB.prepare(
        "SELECT u.want AS want, (SELECT MAX(s.updated) FROM sessions s WHERE s.user = u.id) AS updated " +
          "FROM users u WHERE u.id = ?"
      ).bind(who.user).first();
      if (!state) break;
      if (!state.want || (state.updated && state.updated > want)) {
        source = "live";
        break;
      }
    }
  }
  const row = blog
    ? await env.DB.prepare("SELECT * FROM sessions WHERE user = ? AND blog = ?").bind(who.user, blog).first()
    : await env.DB.prepare("SELECT * FROM sessions WHERE user = ? ORDER BY updated DESC LIMIT 1")
        .bind(who.user).first();
  if (!row) throw new Fault(404, "missing", "저장된 세션이 없습니다");
  const head = {
    ok: true,
    meta,
    source,
    user: row.user,
    blog: row.blog,
    nick: row.nick || "",
    device: row.device,
    valid: Boolean(row.valid),
    names: row.names ? row.names.split(",").filter(Boolean) : [],
    expires: row.expires || null,
    updated: row.updated,
  };
  if (meta) return json(head);
  let state;
  try {
    state = JSON.parse(await open(row.blob, row.iv, env));
  } catch (error) {
    throw new Fault(500, "corrupt", "세션을 복호화하지 못했습니다 — KEY 시크릿을 확인해 주세요");
  }
  return json({ ...head, state });
}

async function drop(request, env, query, who) {
  const blog = query.get("blog");
  const result = blog
    ? await env.DB.prepare("DELETE FROM sessions WHERE user = ? AND blog = ?").bind(who.user, blog).run()
    : await env.DB.prepare("DELETE FROM sessions WHERE user = ?").bind(who.user).run();
  return json({ ok: true, deleted: Number((result.meta && result.meta.changes) || 0) });
}

// ---------------------------------------------------------------------------
// 확장 내려받기
// ---------------------------------------------------------------------------

async function download(request, env) {
  const hint = `확장 zip 이 아직 패키징되지 않았습니다 — ${FALLBACK} 에서 extension/ 폴더를 받아 주세요`;
  const assets = env.ASSETS;
  if (!assets || typeof assets.fetch !== "function") return fail(404, "missing", hint);
  let answer;
  try {
    const url = new URL(request.url);
    url.pathname = "/ink.zip";
    url.search = "";
    answer = await assets.fetch(new Request(url.toString(), { method: "GET" }));
  } catch (error) {
    return fail(404, "missing", hint);
  }
  if (!answer || !answer.ok || !answer.body) return fail(404, "missing", hint);
  return new Response(answer.body, {
    status: 200,
    headers: {
      "Content-Type": "application/zip",
      "Content-Disposition": 'attachment; filename="ink.zip"',
      "Cache-Control": "public, max-age=300",
      "X-Content-Type-Options": "nosniff",
      ...CORS,
    },
  });
}

// ---------------------------------------------------------------------------
// 라우터
// ---------------------------------------------------------------------------

async function route(request, env) {
  const url = new URL(request.url);
  let path = url.pathname.replace(/\/+$/, "") || "/";
  let method = request.method.toUpperCase();
  if (method === "OPTIONS") {
    return new Response(null, { status: 204, headers: { ...CORS } });
  }
  if (path === "/v1/health") path = "/health";
  if (path === "/v1/session") path = "/session";
  if (path === "/session" && method === "POST") method = "PUT";

  if (path === "/health" && method === "GET") return json({ ok: true });
  if (path === "/download" && method === "GET") return download(request, env);
  if (path === "/start" && method === "POST") return start(request, env);
  if (path === "/code" && method === "POST") return reissue(request, env);
  if (path === "/poll" && method === "GET") return poll(request, env);
  if (path === "/stop" && method === "POST") return stop(request, env);
  if (path === "/tokens" && method === "POST") return issue(request, env);
  if (path === "/tokens" && method === "GET") return listing(request, env, url.searchParams);
  if (path.startsWith("/tokens/") && method === "DELETE") {
    return revoke(request, env, decodeURIComponent(path.slice("/tokens/".length)));
  }
  if (path === "/pair" && method === "POST") return pair(request, env);
  if (path === "/pair/claim" && method === "POST") return claim(request, env);

  if (path === "/session") {
    if (method !== "PUT" && method !== "GET" && method !== "DELETE") {
      throw new Fault(404, "unknown", "없는 경로입니다");
    }
    const who = await allow(request, env);
    await touch(env, who);
    if (method === "PUT") return store(request, env, url.searchParams, who);
    if (method === "GET") return read(request, env, url.searchParams, who);
    return drop(request, env, url.searchParams, who);
  }
  throw new Fault(404, "unknown", "없는 경로입니다");
}

async function handle(request, env) {
  try {
    return await route(request, env);
  } catch (error) {
    if (error instanceof Fault) return fail(error.status, error.code, error.message);
    return fail(500, "failed", "서버 오류가 났습니다");
  }
}

export default { fetch: (request, env) => handle(request, env) };
export { hash, same, seal, open, pick, brief, code, token };
