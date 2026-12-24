// Bloub Ink — 서비스 워커(MV3)
//
// 원칙:
//  * NID_AUT·NID_SES 두 쿠키만 읽는다. 쿠키 값은 저장·로그·화면 표시를 하지 않는다.
//  * 수신기는 https://ink.bloub.app 하나로 고정이다. 다른 주소로 보내지 않는다.
//  * 기기 토큰은 chrome.storage.local 에 영구 저장한다 — 한 번 연결하면 브라우저를 껐다 켜거나
//    쿠키가 바뀌어도 다시 입력하지 않고 계속 자동 전송한다(연결을 해제하기 전까지 유효).
//  * 연결하면 6자리 코드를 만들어 화면에 보여 준다 — 그 코드를 에이전트에게 주면 에이전트가
//    /pair/claim 으로 자기 토큰을 받는다. 새 코드 발급(POST /code)으로 다른 에이전트도 붙일 수 있다.
//  * 에이전트가 세션을 새로 요청(GET /session?refresh=1)하면 서버가 users.want 를 세운다.
//    /poll 이 want:true 를 보면 바로 최신 쿠키를 PUT /session 으로 올린다.
//  * 쿠키 쓰기, 자동 로그인 POST, UA/webdriver 조작, 페이지 스크립트 주입은 없다.
//  * 로그인은 사용자가 브라우저에서 평소처럼 직접 한다.

const BASE = "https://ink.bloub.app";
const PROFILE = "https://section.blog.naver.com/ajax/BlogUserInfo.naver";
const wanted = ["NID_AUT", "NID_SES"];
const domains = [".naver.com", "naver.com"];
const delay = 2500;
const pollms = 4000; // 서비스 워커가 살아 있는 동안 /poll 간격
const alarm = "want"; // 서비스 워커가 잠들어 있을 때 30초마다 깨우는 백업

let timer = null;
let polling = null;

async function load() {
  const data = await chrome.storage.local.get(["token", "user", "blog", "nick", "code", "last", "fault"]);
  return {
    token: data.token || "",
    user: data.user || "",
    blog: data.blog || "",
    nick: data.nick || "",
    code: data.code || null,
    last: data.last || null,
    fault: data.fault || null
  };
}

function stamp() {
  return new Date().toISOString();
}

function device() {
  const ua = navigator.userAgent || "";
  if (ua.includes("Whale")) return "whale";
  if (ua.includes("Edg/")) return "edge";
  if (ua.includes("Firefox/")) return "firefox";
  return "chrome";
}

async function grab() {
  const all = await chrome.cookies.getAll({ domain: "naver.com" });
  const now = Date.now() / 1000;
  const out = [];
  for (const name of wanted) {
    const cookie = all.find((c) =>
      c.name === name &&
      domains.includes(String(c.domain || "").toLowerCase()) &&
      c.path === "/" &&
      c.value
    );
    if (!cookie) continue;
    const expired = !cookie.session && typeof cookie.expirationDate === "number" && cookie.expirationDate <= now;
    if (expired) continue;
    const item = {
      name: cookie.name,
      value: cookie.value,
      domain: cookie.domain,
      path: cookie.path,
      secure: Boolean(cookie.secure),
      httpOnly: Boolean(cookie.httpOnly),
      session: Boolean(cookie.session)
    };
    if (!cookie.session && typeof cookie.expirationDate === "number") {
      item.expirationDate = cookie.expirationDate;
    }
    out.push(item);
  }
  return out;
}

function expiry(cookies) {
  let soonest = null;
  for (const cookie of cookies) {
    if (typeof cookie.expirationDate === "number" && cookie.expirationDate > 0) {
      soonest = soonest === null ? cookie.expirationDate : Math.min(soonest, cookie.expirationDate);
    }
  }
  if (soonest === null) return null;
  const d = new Date(soonest * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

async function here() {
  const cookies = await grab();
  const names = cookies.map((c) => c.name);
  return {
    valid: wanted.every((name) => names.includes(name)),
    names: names,
    expires: expiry(cookies)
  };
}

// 네이버 공식 BlogUserInfo — 로그인된 브라우저의 쿠키로 블로그 아이디·닉네임을 찾는다.
// 실패해도 연결은 쿠키만으로 진행한다(나중에 쿠키가 바뀔 때 다시 찾는다).
async function detect() {
  try {
    const response = await fetch(PROFILE, {
      credentials: "include",
      headers: { "Accept": "application/json, text/plain, */*" },
      cache: "no-store"
    });
    if (!response.ok) return null;
    const text = await response.text();
    const at = text.indexOf("{");
    if (at < 0) return null;
    const data = JSON.parse(text.slice(at));
    const result = data && data.result;
    if (!result || !result.isLoggedIn) return null;
    const blog = typeof result.domainIdOrUserId === "string" ? result.domainIdOrUserId.trim() : "";
    const nick = typeof result.nickName === "string" ? result.nickName.trim().slice(0, 64) : "";
    return blog ? { blog: blog, nick: nick } : null;
  } catch (e) {
    return null;
  }
}

async function badge(ok) {
  try {
    await chrome.action.setBadgeText({ text: ok ? "✓" : "!" });
    await chrome.action.setBadgeBackgroundColor({ color: ok ? "#03C75A" : "#C0392B" });
  } catch (e) { /* 배지 실패는 덤이다 */ }
}

// 저장된 연결을 비운다. 서버가 토큰을 더는 받지 않거나(401) 사용자가 연결을 해제했을 때.
async function forget() {
  await chrome.storage.local.remove(["token", "user", "blog", "nick", "code", "last", "fault"]);
  await chrome.alarms.clear(alarm);
}

// 답을 기다리는 사이에 해제했거나 새로 연결했으면 옛 토큰의 401 은 상관없는 소식이다.
async function lost(token) {
  if ((await load()).token !== token) return { ok: false, code: "revoked", message: "연결이 바뀌었어요. 다시 해 주세요." };
  await forget();
  return fail("revoked", "연결이 끊겼어요. 다시 연결해 주세요.");
}

async function fail(code, message) {
  await chrome.storage.local.set({ fault: { at: stamp(), code: code, message: message } });
  await badge(false);
  return { ok: false, code: code, message: message };
}

// 팝업의 "연결" — 쿠키를 읽고 네이버 아이디를 찾아 POST /start.
// 돌려받은 확장 토큰·6자리 코드·감지된 아이디를 저장한다.
async function connect() {
  const cookies = await grab();
  if (cookies.length < wanted.length) {
    const missing = wanted.filter((name) => !cookies.some((c) => c.name === name));
    return fail("missing", `네이버에 로그인돼 있지 않아요 (없는 쿠키: ${missing.join(", ")}) — 브라우저에서 직접 로그인해 주세요.`);
  }
  const found = await detect();
  const body = {
    schema: 1,
    captured: stamp(),
    cookies: cookies,
    blog: found ? found.blog : "",
    nick: found ? found.nick : "",
    device: device()
  };
  try {
    const response = await fetch(BASE + "/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    let data = {};
    try { data = await response.json(); } catch (e) { data = {}; }
    if (!response.ok || !data.ok || !data.token || !data.code) {
      return fail(data.code || "denied", data.error || `수신기가 거절했습니다 (HTTP ${response.status})`);
    }
    const delivery = {
      at: data.saved || stamp(),
      reason: "connect",
      saved: data.saved || null,
      valid: Boolean(data.valid),
      names: Array.isArray(data.names) ? data.names : [],
      expires: data.loginExpires || null
    };
    await chrome.storage.local.set({
      token: data.token,
      user: data.user || "",
      blog: data.blog || "",
      nick: data.nick || "",
      code: { value: data.code, expires: data.expires || null },
      last: delivery,
      fault: null
    });
    await badge(true);
    startpoll();
    return { ok: true, blog: data.blog || "", nick: data.nick || "", code: data.code, expires: data.expires || null, last: delivery };
  } catch (e) {
    return fail("offline", "수신기에 닿지 못했습니다 — 인터넷 연결을 확인해 주세요.");
  }
}

// 이미 연결된 확장의 새 코드 — POST /code (확장 토큰 Bearer).
// 실패해도 fault 로 남기지 않는다. 세션 전달은 멀쩡한데 "전달 안 됨"으로 보이면 안 된다.
async function renew() {
  const config = await load();
  if (!config.token) return { ok: false, code: "unpaired", message: "먼저 연결해 주세요." };
  try {
    const response = await fetch(BASE + "/code", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + config.token },
      body: "{}"
    });
    let data = {};
    try { data = await response.json(); } catch (e) { data = {}; }
    if (response.status === 401) return lost(config.token);
    if (!response.ok || !data.ok || !data.code) {
      return { ok: false, code: data.code || "denied", message: data.error || `새 코드를 받지 못했습니다 (HTTP ${response.status})` };
    }
    const patch = { code: { value: data.code, expires: data.expires || null } };
    if (data.blog) patch.blog = data.blog;
    if (data.nick) patch.nick = data.nick;
    await chrome.storage.local.set(patch);
    return { ok: true, code: data.code, expires: data.expires || null, blog: data.blog || config.blog || "", nick: data.nick || config.nick || "" };
  } catch (e) {
    return { ok: false, code: "offline", message: "수신기에 닿지 못했습니다 — 인터넷 연결을 확인해 주세요." };
  }
}

// 연결 해제 — 서버의 세션을 지우고 에이전트 토큰까지 폐기한 다음에만 여기 것을 비운다.
async function stop() {
  const config = await load();
  if (config.token) {
    try {
      const response = await fetch(BASE + "/stop", {
        method: "POST",
        headers: { "Authorization": "Bearer " + config.token }
      });
      if (!response.ok && response.status !== 401) {
        return { ok: false, message: `연결을 해제하지 못했어요. (HTTP ${response.status})` };
      }
    } catch (e) {
      return { ok: false, message: "서버에 닿지 못해 해제하지 못했어요. 인터넷 연결을 확인해 주세요." };
    }
  }
  await forget();
  await chrome.action.setBadgeText({ text: "" });
  return { ok: true };
}

async function deliver(reason) {
  const config = await load();
  if (!config.token) {
    return { ok: false, code: "unpaired", message: "먼저 연결해 주세요." }; // 연결 전에 로그인한 것은 오류가 아니다
  }
  const cookies = await grab();
  if (cookies.length < wanted.length) {
    const missing = wanted.filter((name) => !cookies.some((c) => c.name === name));
    return fail("missing", `네이버에 로그인돼 있지 않아요 (없는 쿠키: ${missing.join(", ")}) — 브라우저에서 직접 로그인해 주세요.`);
  }
  // 네이버 계정을 바꿔 로그인했을 수 있으니 매번 다시 찾는다. 쿠키가 바뀐 직후에 못 찾았으면
  // 옛 아이디를 붙이지 않고 비워 둔다. 새 계정의 쿠키가 옛 블로그 이름으로 저장되면 안 된다.
  const found = await detect();
  const same = reason !== "changed";
  const blog = found ? found.blog : same ? config.blog : "";
  const nick = found ? found.nick : same ? config.nick : "";
  const body = {
    schema: 1,
    captured: stamp(),
    cookies: cookies,
    blog: blog || "",
    nick: nick || ""
  };
  try {
    const response = await fetch(BASE + "/session", {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + config.token
      },
      body: JSON.stringify(body)
    });
    let data = {};
    try { data = await response.json(); } catch (e) { data = {}; }
    if (response.status === 401) return lost(config.token);
    if (!response.ok || !data.ok) {
      const message = data.error || `수신기가 거절했습니다 (HTTP ${response.status})`;
      return fail(data.code || "denied", message);
    }
    const delivery = {
      at: data.saved || stamp(),
      reason: reason || "manual",
      saved: data.saved || null,
      valid: Boolean(data.valid),
      names: Array.isArray(data.names) ? data.names : [],
      expires: data.expires || null
    };
    const patch = { last: delivery, fault: null };
    if (blog !== config.blog) patch.blog = blog;
    if (nick !== config.nick) patch.nick = nick;
    await chrome.storage.local.set(patch);
    await badge(true);
    return { ok: true, ...delivery };
  } catch (e) {
    return fail("offline", "수신기에 닿지 못했습니다 — 인터넷 연결을 확인해 주세요.");
  }
}

// 서버가 세운 want(강제 동기화 요청)를 보고 있으면 바로 최신 쿠키를 올린다.
async function poll() {
  const config = await load();
  if (!config.token) return;
  try {
    const response = await fetch(BASE + "/poll", {
      headers: { "Authorization": "Bearer " + config.token },
      cache: "no-store"
    });
    if (response.status === 401) {
      await lost(config.token);
      return;
    }
    if (!response.ok) return;
    const data = await response.json();
    if (data && data.ok && data.claimed && config.code && !config.code.claimed) {
      const now = (await load()).code; // 그사이 새 코드를 만들었으면 건드리지 않는다
      if (now && now.value === config.code.value) await chrome.storage.local.set({ code: { ...now, claimed: true } });
    }
    if (data && data.ok && data.want) await deliver("want");
  } catch (e) { /* 조용히 넘어간다 — 다음 차례에 다시 본다 */ }
}

function loop() {
  if (polling) return;
  polling = setInterval(poll, pollms);
}

async function startpoll() {
  const config = await load();
  if (!config.token) return;
  loop();
  try { await chrome.alarms.create(alarm, { periodInMinutes: 0.5 }); } catch (e) { /* 알람 실패는 덤이다 */ }
}

function schedule(reason) {
  if (timer) clearTimeout(timer);
  timer = setTimeout(() => { timer = null; deliver(reason); }, delay);
}

chrome.cookies.onChanged.addListener((change) => {
  const cookie = change && change.cookie;
  if (!cookie) return;
  if (!wanted.includes(cookie.name)) return;
  if (!domains.includes(String(cookie.domain || "").toLowerCase())) return;
  schedule("changed");
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.action.setBadgeText({ text: "" });
  startpoll();
});

// 브라우저를 다시 켜면 저장된 기기 토큰으로 바로 한 번 전달하고, 폴링을 다시 건다.
chrome.runtime.onStartup.addListener(() => {
  schedule("startup");
  startpoll();
  poll();
});

chrome.alarms.onAlarm.addListener((alarmInfo) => {
  if (!alarmInfo || alarmInfo.name !== alarm) return;
  startpoll();
  poll();
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || typeof message !== "object") return false;
  if (message.type === "status") {
    (async () => {
      // 코드를 보여 주는 동안에는 에이전트가 붙었는지 바로 확인한다.
      if (message.watch) await poll();
      const config = await load();
      const local = await here();
      sendResponse({
        ok: true,
        local: local,
        paired: Boolean(config.token),
        user: config.user,
        blog: config.blog,
        nick: config.nick,
        code: config.code,
        last: config.last,
        fault: config.fault
      });
    })();
    return true;
  }
  if (message.type === "connect") {
    connect().then((result) => sendResponse(result));
    return true;
  }
  if (message.type === "renew") {
    renew().then((result) => sendResponse(result));
    return true;
  }
  if (message.type === "stop") {
    stop().then((result) => sendResponse(result));
    return true;
  }
  if (message.type === "deliver") {
    deliver("manual").then((result) => sendResponse(result));
    return true;
  }
  return false;
});
