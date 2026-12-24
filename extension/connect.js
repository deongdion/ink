// 설정 — 토큰 직접 입력과 연결 해제만 다룬다. 주소는 https://ink.bloub.app 고정이다. 쿠키 값은 다루지 않는다.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);

  // 한마디가 있을 때만 맨 아래에 보인다.
  function mark(text, bad) {
    $("mark").textContent = text;
    $("mark").hidden = !text;
    $("mark").dataset.bad = String(Boolean(bad));
    $("mark").scrollIntoView({ block: "nearest" });
  }

  function show(connected) {
    $("clear").parentElement.hidden = !connected;
    $("token").value = "";
    $("token").placeholder = connected ? "저장됨" : "붙여넣기";
  }

  function load() {
    chrome.storage.local.get(["token"], (data) => show(Boolean(data.token)));
  }

  $("save").addEventListener("click", () => {
    const token = $("token").value.trim();
    if (!token) {
      mark("토큰을 붙여넣어 주세요.", true);
      return;
    }
    if (token.length < 32) {
      mark("토큰이 너무 짧아요. 받은 토큰을 그대로 붙여넣어 주세요.", true);
      return;
    }
    chrome.storage.local.set({ token: token, user: "", blog: "", nick: "", code: null, last: null, fault: null }, () => {
      show(true);
      mark("저장했어요. 처음으로 전달하고 있어요.", false);
      // 결과는 첫 화면이 말해 준다.
      chrome.runtime.sendMessage({ type: "deliver" }, () => {
        void chrome.runtime.lastError;
        mark("", false);
        document.dispatchEvent(new Event("home"));
      });
    });
  });

  // 되돌릴 수 없으니 두 번 눌러야 해제한다.
  let offered = false;

  function offer(on) {
    offered = on;
    $("clear").textContent = on ? "한 번 더 누르면 해제해요" : "연결 해제";
  }

  $("clear").addEventListener("blur", () => offer(false));
  $("clear").addEventListener("click", () => {
    if (!offered) {
      offer(true);
      return;
    }
    offer(false);
    $("clear").disabled = true;
    mark("해제하고 있어요.", false);
    chrome.runtime.sendMessage({ type: "stop" }, (result) => {
      $("clear").disabled = false;
      if (chrome.runtime.lastError || !result || !result.ok) {
        mark((result && result.message) || "연결을 해제하지 못했어요.", true);
        return;
      }
      document.dispatchEvent(new Event("home"));
    });
  });

  $("token").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.isComposing) $("save").click();
  });

  document.addEventListener("settings", () => {
    offer(false);
    mark("", false);
    load();
  });
})();
