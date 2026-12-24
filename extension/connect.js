// 팝업의 연결 설정 — 수신기 주소와 페어링(6자리 코드 → 기기 토큰)만 다룬다. 쿠키 값은 다루지 않는다.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const DEFAULT = "https://ink.bloub.app";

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

  function address() {
    const raw = $("receiver").value.trim() || DEFAULT;
    if (!allowed(raw)) {
      return "";
    }
    return raw.replace(/\/+$/, "");
  }

  // 한마디가 있을 때만 카드 끝에 보인다.
  function mark(text, bad) {
    $("status").textContent = text;
    $("status").hidden = !text;
    $("status").classList.toggle("bad", Boolean(bad));
    $("status").scrollIntoView({ block: "nearest" });
  }

  function show(connected) {
    $("lead").hidden = connected;
    $("pair").textContent = connected ? "새 코드로 다시 연결" : "연결";
    $("clear").hidden = !connected;
    $("token").value = "";
    $("token").placeholder = connected ? "저장됨" : "붙여넣기";
  }

  function load() {
    chrome.storage.local.get(["url", "token"], (data) => {
      $("receiver").value = data.url || DEFAULT;
      show(Boolean(data.token));
    });
  }

  function store(url, token) {
    chrome.storage.local.set({ url: url, token: token, fault: null }, () => {
      show(true);
      mark("연결했어요. 처음으로 전달하고 있어요.", false);
      // 결과는 첫 화면이 말해 준다.
      chrome.runtime.sendMessage({ type: "deliver" }, () => {
        void chrome.runtime.lastError;
        mark("", false);
        document.dispatchEvent(new Event("home"));
      });
    });
  }

  $("pair").addEventListener("click", async () => {
    const url = address();
    if (!url) {
      mark("주소는 https:// 로 시작하거나 이 PC(127.0.0.1)여야 해요.", true);
      return;
    }
    const code = $("code").value.trim();
    if (!/^\d{6}$/.test(code)) {
      mark("숫자 6자리 코드를 넣어 주세요.", true);
      return;
    }
    $("pair").disabled = true;
    mark("코드를 확인하고 있어요.", false);
    try {
      const response = await fetch(url + "/pair/claim", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: code })
      });
      let data = {};
      try { data = await response.json(); } catch (e) { data = {}; }
      if (!response.ok || !data.ok || !data.token) {
        mark(data.error || `연결하지 못했어요. (HTTP ${response.status})`, true);
        $("pair").disabled = false;
        return;
      }
      $("code").value = "";
      $("receiver").value = url;
      store(url, data.token);
    } catch (e) {
      mark("수신기에 닿지 못했어요. 주소와 네트워크를 확인해 주세요.", true);
    }
    $("pair").disabled = false;
  });

  $("save").addEventListener("click", () => {
    const url = address();
    if (!url) {
      mark("주소는 https:// 로 시작하거나 이 PC(127.0.0.1)여야 해요.", true);
      return;
    }
    const token = $("token").value.trim();
    if (!token) {
      mark("토큰을 붙여넣어 주세요.", true);
      return;
    }
    if (token.length < 32) {
      mark("토큰이 너무 짧아요. 받은 토큰을 그대로 붙여넣어 주세요.", true);
      return;
    }
    $("receiver").value = url;
    store(url, token);
  });

  // 되돌릴 수 없으니 두 번 눌러야 지운다.
  let offered = false;

  function offer(on) {
    offered = on;
    $("clear").textContent = on ? "한 번 더 누르면 지워요" : "연결 지우기";
  }

  $("clear").addEventListener("blur", () => offer(false));
  $("clear").addEventListener("click", () => {
    if (!offered) {
      offer(true);
      return;
    }
    offer(false);
    chrome.storage.local.remove(["token", "last", "fault"], () => {
      show(false);
      mark("연결을 지웠어요.", false);
    });
  });

  for (const [field, button] of [["receiver", "pair"], ["code", "pair"], ["token", "save"]]) {
    $(field).addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.isComposing) $(button).click(); });
  }

  document.addEventListener("settings", () => {
    offer(false);
    mark("", false);
    load();
  });
})();
