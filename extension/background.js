// nbcomponents 네이버 세션 전달 — 서비스 워커(MV3)
//
// 원칙:
//  * NID_AUT·NID_SES 두 쿠키만 읽는다. 쿠키 값은 저장·로그·화면 표시를 하지 않는다.
//  * 같은 PC의 loopback 수신기(기본 http://127.0.0.1:8766)로만 보낸다.
//  * 쿠키 쓰기, 자동 로그인 POST, UA/webdriver 조작, 페이지 스크립트 주입은 없다.
//  * 로그인은 사용자가 브라우저에서 평소처럼 직접 한다.

const DEFAULT_RECEIVER = "http://127.0.0.1:8766";
const ALLOWED_COOKIES = ["NID_AUT", "NID_SES"];
const ALLOWED_DOMAINS = [".naver.com", "naver.com"];
const DEBOUNCE_MS = 2500;

let debounceTimer = null;

function isLoopback(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" && (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost");
  } catch (e) {
    return false;
  }
}

async function getConfig() {
  const data = await chrome.storage.local.get(["receiverUrl", "pairingToken", "lastDelivery", "lastError"]);
  return {
    receiverUrl: data.receiverUrl || DEFAULT_RECEIVER,
    pairingToken: data.pairingToken || "",
    lastDelivery: data.lastDelivery || null,
    lastError: data.lastError || null
  };
}

function isoNow() {
  return new Date().toISOString();
}

async function readAllowedCookies() {
  const all = await chrome.cookies.getAll({ domain: "naver.com" });
  const now = Date.now() / 1000;
  const out = [];
  for (const name of ALLOWED_COOKIES) {
    const cookie = all.find((c) =>
      c.name === name &&
      ALLOWED_DOMAINS.includes(String(c.domain || "").toLowerCase()) &&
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

function expiryOf(cookies) {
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

async function localStatus() {
  const cookies = await readAllowedCookies();
  const names = cookies.map((c) => c.name);
  return {
    hasLogin: ALLOWED_COOKIES.every((name) => names.includes(name)),
    names: names,
    expiresAt: expiryOf(cookies)
  };
}

async function setBadge(ok) {
  try {
    await chrome.action.setBadgeText({ text: ok ? "✓" : "!" });
    await chrome.action.setBadgeBackgroundColor({ color: ok ? "#03C75A" : "#C0392B" });
  } catch (e) { /* 배지 실패는 덤이다 */ }
}

async function saveError(code, message) {
  await chrome.storage.local.set({ lastError: { at: isoNow(), code: code, message: message } });
  await setBadge(false);
  return { ok: false, code: code, message: message };
}

async function deliverSession(reason) {
  const config = await getConfig();
  if (!config.pairingToken) {
    return saveError("NOT_PAIRED", "페어링 토큰이 없습니다 — 확장 옵션에서 붙여넣어 주세요.");
  }
  if (!isLoopback(config.receiverUrl)) {
    return saveError("BAD_RECEIVER", "수신기 주소는 이 PC의 loopback(127.0.0.1)만 됩니다.");
  }
  const cookies = await readAllowedCookies();
  if (cookies.length < ALLOWED_COOKIES.length) {
    const missing = ALLOWED_COOKIES.filter((name) => !cookies.some((c) => c.name === name));
    return saveError("NOT_LOGGED_IN", `네이버에 로그인돼 있지 않아요 (없는 쿠키: ${missing.join(", ")}) — 브라우저에서 직접 로그인해 주세요.`);
  }
  const body = {
    schema: 1,
    capturedAt: isoNow(),
    cookies: cookies
  };
  try {
    const response = await fetch(config.receiverUrl.replace(/\/+$/, "") + "/v1/session", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + config.pairingToken
      },
      body: JSON.stringify(body)
    });
    let data = {};
    try { data = await response.json(); } catch (e) { data = {}; }
    if (!response.ok || !data.ok) {
      const message = data.error || `수신기가 거절했습니다 (HTTP ${response.status})`;
      return saveError(data.code || "RECEIVER_REJECTED", message);
    }
    const delivery = {
      at: isoNow(),
      reason: reason || "manual",
      savedAt: data.savedAt || null,
      hasLogin: Boolean(data.hasLogin),
      names: Array.isArray(data.names) ? data.names : [],
      expiresAt: data.expiresAt || null
    };
    await chrome.storage.local.set({ lastDelivery: delivery, lastError: null });
    await setBadge(true);
    return { ok: true, ...delivery };
  } catch (e) {
    return saveError("RECEIVER_UNREACHABLE", "로컬 수신기에 닿지 못했습니다 — 이 PC에서 components.session.serve() 가 떠 있는지 확인해 주세요.");
  }
}

function scheduleDeliver(reason) {
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => { debounceTimer = null; deliverSession(reason); }, DEBOUNCE_MS);
}

chrome.cookies.onChanged.addListener((changeInfo) => {
  const cookie = changeInfo && changeInfo.cookie;
  if (!cookie) return;
  if (!ALLOWED_COOKIES.includes(cookie.name)) return;
  if (!ALLOWED_DOMAINS.includes(String(cookie.domain || "").toLowerCase())) return;
  scheduleDeliver("cookie-changed");
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.action.setBadgeText({ text: "" });
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || typeof message !== "object") return false;
  if (message.type === "status") {
    (async () => {
      const config = await getConfig();
      const local = await localStatus();
      sendResponse({
        ok: true,
        local: local,
        paired: Boolean(config.pairingToken),
        receiverUrl: config.receiverUrl,
        lastDelivery: config.lastDelivery,
        lastError: config.lastError
      });
    })();
    return true;
  }
  if (message.type === "deliver") {
    deliverSession("manual").then((result) => sendResponse(result));
    return true;
  }
  return false;
});
