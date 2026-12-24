// Bloub Ink — 서비스 워커(MV3)
//
// 원칙:
//  * NID_AUT·NID_SES 두 쿠키만 읽는다. 쿠키 값은 저장·로그·화면 표시를 하지 않는다.
//  * 수신기는 설정한 곳 하나뿐이다 — HTTPS 원격(기본 제안 https://ink.bloub.app) 또는
//    이 PC의 loopback(http://127.0.0.1:8766 · http://localhost:8766). 그 밖의 http 는 거부한다.
//  * 기기 토큰은 chrome.storage.local 에 영구 저장한다 — 한 번 페어링하면 브라우저를 껐다 켜거나
//    쿠키가 바뀌어도 다시 입력하지 않고 계속 자동 전송한다(서버에서 폐기하기 전까지 유효).
//  * 쿠키 쓰기, 자동 로그인 POST, UA/webdriver 조작, 페이지 스크립트 주입은 없다.
//  * 로그인은 사용자가 브라우저에서 평소처럼 직접 한다.

const fallback = "https://ink.bloub.app";
const wanted = ["NID_AUT", "NID_SES"];
const domains = [".naver.com", "naver.com"];
const delay = 2500;

let timer = null;

// HTTPS 원격은 어디든, http 는 이 PC의 loopback 만.
function allowed(url) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:") return true;
    return parsed.protocol === "http:" && (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost");
  } catch (e) {
    return false;
  }
}

async function load() {
  const data = await chrome.storage.local.get(["url", "token", "last", "fault"]);
  return {
    url: data.url || fallback,
    token: data.token || "",
    last: data.last || null,
    fault: data.fault || null
  };
}

function stamp() {
  return new Date().toISOString();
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

async function badge(ok) {
  try {
    await chrome.action.setBadgeText({ text: ok ? "✓" : "!" });
    await chrome.action.setBadgeBackgroundColor({ color: ok ? "#03C75A" : "#C0392B" });
  } catch (e) { /* 배지 실패는 덤이다 */ }
}

async function fail(code, message) {
  await chrome.storage.local.set({ fault: { at: stamp(), code: code, message: message } });
  await badge(false);
  return { ok: false, code: code, message: message };
}

async function deliver(reason) {
  const config = await load();
  if (!config.token) {
    return fail("unpaired", "페어링이 필요합니다 — 확장 팝업의 연결 설정에서 6자리 코드를 넣고 연결해 주세요.");
  }
  if (!allowed(config.url)) {
    return fail("wrong", "수신기 주소는 HTTPS(ink.bloub.app 등) 또는 이 PC의 loopback(127.0.0.1)만 됩니다.");
  }
  const cookies = await grab();
  if (cookies.length < wanted.length) {
    const missing = wanted.filter((name) => !cookies.some((c) => c.name === name));
    return fail("missing", `네이버에 로그인돼 있지 않아요 (없는 쿠키: ${missing.join(", ")}) — 브라우저에서 직접 로그인해 주세요.`);
  }
  const body = {
    schema: 1,
    captured: stamp(),
    cookies: cookies
  };
  try {
    const response = await fetch(config.url.replace(/\/+$/, "") + "/session", {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + config.token
      },
      body: JSON.stringify(body)
    });
    let data = {};
    try { data = await response.json(); } catch (e) { data = {}; }
    if (!response.ok || !data.ok) {
      const message = data.error || `수신기가 거절했습니다 (HTTP ${response.status})`;
      return fail(data.code || "denied", message);
    }
    const delivery = {
      at: stamp(),
      reason: reason || "manual",
      saved: data.saved || null,
      valid: Boolean(data.valid),
      names: Array.isArray(data.names) ? data.names : [],
      expires: data.expires || null
    };
    await chrome.storage.local.set({ last: delivery, fault: null });
    await badge(true);
    return { ok: true, ...delivery };
  } catch (e) {
    return fail("offline", "수신기에 닿지 못했습니다 — 주소와 연결 상태(ink.bloub.app 또는 이 PC의 components.session.serve())를 확인해 주세요.");
  }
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
});

// 브라우저를 다시 켜면 저장된 기기 토큰으로 바로 한 번 전달한다.
chrome.runtime.onStartup.addListener(() => {
  schedule("startup");
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || typeof message !== "object") return false;
  if (message.type === "status") {
    (async () => {
      const config = await load();
      const local = await here();
      sendResponse({
        ok: true,
        local: local,
        paired: Boolean(config.token),
        url: config.url,
        last: config.last,
        fault: config.fault
      });
    })();
    return true;
  }
  if (message.type === "deliver") {
    deliver("manual").then((result) => sendResponse(result));
    return true;
  }
  return false;
});
