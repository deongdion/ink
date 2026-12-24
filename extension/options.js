// 옵션 — 수신기 주소(고정 loopback)와 페어링 토큰만 저장한다. 쿠키 값은 다루지 않는다.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);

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

  function mark(text, bad) {
    const el = $("status");
    el.textContent = text;
    el.className = "status" + (bad ? " bad" : "");
  }

  function load() {
    chrome.storage.local.get(["token"], (data) => {
      if (data.token) {
        $("token").value = "";
        $("token").placeholder = "토큰이 저장돼 있습니다 — 바꾸려면 새로 붙여넣으세요";
        mark("토큰 저장됨", false);
      }
    });
  }

  $("save").addEventListener("click", () => {
    const token = $("token").value.trim();
    if (!token) {
      mark("토큰을 붙여넣어 주세요", true);
      return;
    }
    if (token.length < 32) {
      mark("토큰이 너무 짧습니다 — components.session.pair() 로 만든 토큰을 붙여넣어 주세요", true);
      return;
    }
    chrome.storage.local.set({ url: "http://127.0.0.1:8766", token: token }, () => {
      $("token").value = "";
      $("token").placeholder = "토큰이 저장돼 있습니다 — 바꾸려면 새로 붙여넣으세요";
      mark("저장됨", false);
    });
  });

  $("clear").addEventListener("click", () => {
    chrome.storage.local.remove(["token", "last", "fault"], () => {
      $("token").value = "";
      $("token").placeholder = "components.session.pair() 로 만든 토큰을 붙여넣으세요";
      mark("토큰을 지웠습니다", false);
    });
  });

  press();
  load();
})();
