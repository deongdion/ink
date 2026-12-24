// 옵션 — 수신기 주소와 페어링(6자리 코드 → 기기 토큰)만 다룬다. 쿠키 값은 다루지 않는다.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const DEFAULT = "https://ink.bloub.app";

  // From BloubAgent/client src/platform/press.ts: a quick click still shows the press.
  const hold = 140;

  function press() {
    document.addEventListener("pointerdown", ({ button, target }) => {
      const pressed = button === 0 && target instanceof Element ? target.closest("button:enabled") : null;
      if (!pressed) return;
      const since = performance.now();
      pressed.style.setProperty("--pressedwidth", `${pressed.offsetWidth}`);
      pressed.style.setProperty("--pressedheight", `${pressed.offsetHeight}`);
      pressed.dataset.pressed = "";
      const release = () => {
        removeEventListener("pointerup", release);
        removeEventListener("pointercancel", release);
        setTimeout(() => { delete pressed.dataset.pressed; }, Math.max(0, hold - (performance.now() - since)));
      };
      addEventListener("pointerup", release);
      addEventListener("pointercancel", release);
    });
  }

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

  function mark(text, bad) {
    const el = $("status");
    el.textContent = text;
    el.className = "status" + (bad ? " bad" : "");
  }

  function connected() {
    $("token").value = "";
    $("token").placeholder = "토큰이 저장돼 있습니다 — 바꾸려면 새로 붙여넣으세요";
    $("code").placeholder = "새 코드로 다시 연결";
    mark("연결됨 — 기기 토큰이 영구 저장돼 있습니다", false);
  }

  function load() {
    chrome.storage.local.get(["url", "token"], (data) => {
      $("receiver").value = data.url || DEFAULT;
      if (data.token) {
        connected();
      } else {
        mark("아직 연결되지 않았습니다", true);
      }
    });
  }

  function store(url, token) {
    chrome.storage.local.set({ url: url, token: token, fault: null }, () => {
      connected();
      chrome.runtime.sendMessage({ type: "deliver" }, () => {});
    });
  }

  $("pair").addEventListener("click", async () => {
    const url = address();
    if (!url) {
      mark("수신기 주소는 HTTPS(ink.bloub.app 등) 또는 이 PC의 loopback만 됩니다", true);
      return;
    }
    const code = $("code").value.trim();
    if (!/^\d{6}$/.test(code)) {
      mark("6자리 숫자 코드를 입력해 주세요", true);
      return;
    }
    $("pair").disabled = true;
    mark("코드 확인 중…", false);
    try {
      const response = await fetch(url + "/pair/claim", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: code })
      });
      let data = {};
      try { data = await response.json(); } catch (e) { data = {}; }
      if (!response.ok || !data.ok || !data.token) {
        mark(data.error || `연결하지 못했습니다 (HTTP ${response.status})`, true);
        $("pair").disabled = false;
        return;
      }
      $("code").value = "";
      $("receiver").value = url;
      store(url, data.token);
    } catch (e) {
      mark("수신기에 닿지 못했습니다 — 주소와 네트워크를 확인해 주세요", true);
    }
    $("pair").disabled = false;
  });

  $("save").addEventListener("click", () => {
    const url = address();
    if (!url) {
      mark("수신기 주소는 HTTPS(ink.bloub.app 등) 또는 이 PC의 loopback만 됩니다", true);
      return;
    }
    const token = $("token").value.trim();
    if (!token) {
      mark("토큰을 붙여넣어 주세요", true);
      return;
    }
    if (token.length < 32) {
      mark("토큰이 너무 짧습니다 — 발급받은 기기 토큰을 붙여넣어 주세요", true);
      return;
    }
    $("receiver").value = url;
    store(url, token);
  });

  $("clear").addEventListener("click", () => {
    chrome.storage.local.remove(["token", "last", "fault"], () => {
      $("token").value = "";
      $("token").placeholder = "발급받은 토큰을 붙여넣으세요";
      $("code").placeholder = "000000";
      mark("연결을 지웠습니다", false);
    });
  });

  press();
  load();
})();
