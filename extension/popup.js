// 팝업 — 상태 표시 · 연결 · 6자리 코드. 쿠키 값은 화면에도 저장소에도 남기지 않는다.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const names = ["NID_AUT", "NID_SES"];
  // 자주 보는 오류는 짧게. 나머지는 수신기가 준 말을 그대로 보여 준다.
  const words = {
    missing: "네이버에 로그인하면 알아서 전달해요.",
    offline: "수신기에 닿지 못했어요. 인터넷 연결을 확인해 주세요.",
    unpaired: "연결을 눌러 6자리 코드를 만들어 주세요.",
    wrong: "수신기 주소가 올바르지 않아요."
  };
  let paired = false;
  let current = { value: "", expires: null };
  let tried = false;
  let ticking = null;

  // 아바타의 기분과 표정. BloubAgent/client src/agent/presence.ts 와 같은 뜻으로 쓴다.
  function feel(mood, expression) {
    $("avatar").setAttribute("mood", mood);
    $("avatar").setAttribute("expression", expression || "auto");
  }

  function plate(text, settled) {
    $("badge").textContent = text;
    $("badge").dataset.settled = String(Boolean(settled));
  }

  function say(text, bad) {
    $("notice").hidden = !text;
    $("notice").classList.toggle("bad", Boolean(bad));
    $("notice").textContent = text || "";
  }

  function complain(fault) {
    if (!fault) {
      say("", false);
      return;
    }
    const text = fault.code === "unpaired" ? words.unpaired : words[fault.code] || fault.message || "전달하지 못했어요.";
    say(text, fault.code !== "missing");
  }

  function ago(at) {
    const then = new Date(at);
    if (Number.isNaN(then.getTime())) return "—";
    const minutes = Math.floor((Date.now() - then.getTime()) / 60000);
    if (minutes < 1) return "방금";
    if (minutes < 60) return `${minutes}분 전`;
    if (minutes < 1440) return `${Math.floor(minutes / 60)}시간 전`;
    return then.toLocaleDateString("ko-KR");
  }

  // 6자리 코드와 남은 시간. 만료됐으면 새 코드를 받으라고 말한다.
  function tick() {
    const now = Date.now();
    const until = current.expires ? new Date(current.expires).getTime() : 0;
    const left = until - now;
    const alive = Boolean(current.value) && left > 0;
    $("paircode").textContent = alive ? current.value : "------";
    $("paircode").dataset.alive = String(alive);
    $("copy").disabled = !alive;
    if (alive) {
      const seconds = Math.ceil(left / 1000);
      $("pairleft").textContent = `${Math.floor(seconds / 60)}분 ${String(seconds % 60).padStart(2, "0")}초 남았어요 · 5분 안에 한 번만 쓸 수 있어요`;
    } else {
      $("pairleft").textContent = current.value
        ? "코드가 만료됐어요 — 새 코드 발급을 눌러 주세요"
        : "새 코드 발급을 눌러 주세요";
    }
  }

  function render(status) {
    const local = status.local || {};
    const found = names.filter((name) => (local.names || []).includes(name));
    const last = status.last;
    // 연결 전의 오류는 "연결 필요" 하나로 충분하다.
    const fault = status.paired ? status.fault : null;
    paired = Boolean(status.paired);
    current = status.code && status.code.value ? status.code : { value: "", expires: null };

    $("login").textContent = local.valid ? "로그인됨" : found.length ? "다시 로그인 필요" : "로그인 안 됨";
    $("login").title = names.map((name) => `${name} ${found.includes(name) ? "있음" : "없음"}`).join(", ");
    $("expiryrow").hidden = !local.valid;
    $("expiry").textContent = local.expires ? local.expires.slice(0, 10).split("-").map(Number).join(". ") + "." : "브라우저를 닫을 때";
    $("expiry").title = local.expires || "";
    $("delivery").textContent = last ? (last.valid ? ago(last.at) : "실패") : "아직 없음";
    $("delivery").title = last && last.at ? new Date(last.at).toLocaleString("ko-KR") : "";

    $("unlinked").hidden = paired;
    $("linked").hidden = !paired;
    $("who").textContent = status.blog || "아직 못 찾음";
    $("who").title = status.blog || "";
    $("whoNick").textContent = status.nick || "—";
    $("deliver").disabled = !paired || !local.valid;

    if (!paired) {
      plate("연결 필요");
      feel("idle", "curious");
    } else if (!local.valid) {
      plate("로그인 필요");
      feel("idle", "curious");
    } else if (fault || (last && !last.valid)) {
      plate("전달 안 됨");
      feel("idle", "sorry");
    } else if (last) {
      plate("전달됨", true);
      feel("idle", "smile");
    } else {
      plate("연결됨", true);
      feel("idle");
    }

    complain(fault);
    tick();

    // 예전 버전에서 연결만 해 둔 경우: 한 번 더 전달해 네이버 아이디를 찾아 채운다.
    if (paired && local.valid && !status.blog && !tried) {
      tried = true;
      chrome.runtime.sendMessage({ type: "deliver" }, () => {
        void chrome.runtime.lastError;
        refresh();
      });
    }
  }

  // 화면은 이 팝업 하나뿐이다. 첫 화면과 고급 설정이 서로 자리를 바꾼다.
  function turn(settings) {
    $("home").hidden = settings;
    $("settings").hidden = !settings;
    if (settings) {
      document.dispatchEvent(new Event("settings"));
      $("back").focus();
    } else {
      refresh();
    }
  }

  function refresh(refused) {
    chrome.runtime.sendMessage({ type: "status" }, (status) => {
      if (chrome.runtime.lastError || !status || !status.ok) {
        plate("확인 실패");
        return;
      }
      render(status);
      if (refused && paired) say(refused.message || "전달하지 못했어요.", true);
    });
  }

  $("connect").addEventListener("click", () => {
    $("connect").disabled = true;
    $("connect").textContent = "연결 중";
    say("", false);
    plate("연결 중");
    feel("working");
    chrome.runtime.sendMessage({ type: "connect" }, (result) => {
      $("connect").disabled = false;
      $("connect").textContent = "연결";
      if (chrome.runtime.lastError || !result) {
        say("연결하지 못했어요.", true);
      } else if (!result.ok) {
        say(result.message || "연결하지 못했어요.", result.code !== "missing");
      }
      refresh();
    });
  });

  $("renew").addEventListener("click", () => {
    $("renew").disabled = true;
    chrome.runtime.sendMessage({ type: "renew" }, (result) => {
      $("renew").disabled = false;
      if (!chrome.runtime.lastError && result && result.ok) {
        say("새 코드를 만들었어요.", false);
      } else if (!chrome.runtime.lastError && result) {
        say(result.message || "새 코드를 받지 못했어요.", true);
      }
      refresh();
    });
  });

  function copied() {
    const button = $("copy");
    const before = button.textContent;
    button.textContent = "복사됨";
    setTimeout(() => { button.textContent = before; }, 1500);
  }

  $("copy").addEventListener("click", async () => {
    if (!current.value) return;
    try {
      await navigator.clipboard.writeText(current.value);
      copied();
      return;
    } catch (e) { /* 아래 대체 경로 */ }
    const area = document.createElement("textarea");
    area.value = current.value;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); copied(); } catch (e) { say("복사하지 못했어요.", true); }
    area.remove();
  });

  $("deliver").addEventListener("click", () => {
    if (!paired) return;
    $("deliver").disabled = true;
    $("deliver").textContent = "전달 중";
    say("", false);
    plate("전달 중");
    feel("working");
    chrome.runtime.sendMessage({ type: "deliver" }, (result) => {
      $("deliver").textContent = "지금 전달";
      refresh(chrome.runtime.lastError || !result ? { code: "", message: "" } : result.ok ? null : result);
    });
  });

  // 누르면 말랑하게 눌리고, 잡아당기면 볼이 늘어난다.
  $("avatar").addEventListener("pointerdown", () => $("avatar").setAttribute("pressed", ""));
  for (const name of ["pointerup", "pointercancel"]) addEventListener(name, () => $("avatar").removeAttribute("pressed"));

  $("options").addEventListener("click", () => turn(true));
  $("back").addEventListener("click", () => turn(false));
  document.addEventListener("home", () => turn(false));

  if (!ticking) ticking = setInterval(tick, 1000);
  refresh();
})();
