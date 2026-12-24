// 고급 설정 — 기기 토큰 직접 입력·연결 지우기만 다룬다. 주소는 https://ink.bloub.app 고정이다. 쿠키 값은 다루지 않는다.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);

  // 한마디가 있을 때만 카드 끝에 보인다.
  function mark(text, bad) {
    $("status").textContent = text;
    $("status").hidden = !text;
    $("status").classList.toggle("bad", Boolean(bad));
    $("status").scrollIntoView({ block: "nearest" });
  }

  function show(connected) {
    $("clear").hidden = !connected;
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
    chrome.storage.local.set({ token: token, user: "", blog: "", nick: "", code: null, fault: null }, () => {
      show(true);
      mark("연결했어요. 처음으로 전달하고 있어요.", false);
      // 결과는 첫 화면이 말해 준다.
      chrome.runtime.sendMessage({ type: "deliver" }, () => {
        void chrome.runtime.lastError;
        mark("", false);
        document.dispatchEvent(new Event("home"));
      });
    });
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
    chrome.storage.local.remove(["token", "user", "blog", "nick", "code", "last", "fault"], () => {
      show(false);
      mark("연결을 지웠어요.", false);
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
