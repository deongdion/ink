// 팝업 — 상태 표시와 "지금 전달" 버튼. 쿠키 값은 화면에도 저장소에도 남기지 않는다.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const names = ["NID_AUT", "NID_SES"];
  // 자주 보는 오류는 짧게. 나머지는 수신기가 준 말을 그대로 보여 준다.
  const words = {
    missing: "네이버에 로그인하면 알아서 전달해요.",
    offline: "수신기에 닿지 못했어요. 주소와 네트워크를 확인해 주세요.",
    wrong: "수신기 주소가 올바르지 않아요. 연결 설정에서 고쳐 주세요."
  };
  let paired = false;

  // 아바타의 기분과 표정. BloubAgent/client src/agent/presence.ts 와 같은 뜻으로 쓴다.
  function feel(mood, expression) {
    $("avatar").setAttribute("mood", mood);
    $("avatar").setAttribute("expression", expression || "auto");
  }

  function plate(text, tone) {
    $("badge").textContent = text;
    $("badge").dataset.tone = tone || "";
  }

  function complain(fault) {
    $("error").hidden = !fault;
    $("error").classList.toggle("bad", Boolean(fault) && fault.code !== "missing");
    $("error").textContent = fault ? words[fault.code] || fault.message || "전달하지 못했어요." : "";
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

  function render(status) {
    const local = status.local || {};
    const found = names.filter((name) => (local.names || []).includes(name));
    const last = status.last;
    // 연결 전의 오류는 "연결 필요" 하나로 충분하다.
    const fault = status.paired ? status.fault : null;
    paired = Boolean(status.paired);

    $("login").textContent = local.valid ? "로그인됨" : found.length ? "다시 로그인 필요" : "로그인 안 됨";
    $("login").title = names.map((name) => `${name} ${found.includes(name) ? "있음" : "없음"}`).join(", ");
    $("expiryrow").hidden = !local.valid;
    $("expiry").textContent = local.expires ? local.expires.slice(0, 10).split("-").map(Number).join(". ") + "." : "브라우저를 닫을 때";
    $("expiry").title = local.expires || "";
    $("delivery").textContent = last ? (last.valid ? ago(last.at) : "실패") : "아직 없음";
    $("delivery").title = last && last.at ? new Date(last.at).toLocaleString("ko-KR") : "";

    if (!paired) {
      plate("연결 필요", "attention");
      feel("idle", "curious");
    } else if (!local.valid) {
      plate("로그인 필요", "attention");
      feel("idle", "curious");
    } else if (fault || (last && !last.valid)) {
      plate("전달 안 됨", "bad");
      feel("idle", "sorry");
    } else if (last) {
      plate("전달됨", "good");
      feel("idle", "smile");
    } else {
      plate("전달 준비됨");
      feel("idle");
    }

    complain(fault);
    $("deliver").textContent = paired ? "지금 전달" : "연결하기";
    $("deliver").disabled = false;
  }

  // 화면은 이 팝업 하나뿐이다. 첫 화면과 연결 설정이 서로 자리를 바꾼다.
  function turn(settings) {
    $("home").hidden = settings;
    $("settings").hidden = !settings;
    if (settings) {
      document.dispatchEvent(new Event("settings"));
      (paired ? $("back") : $("code")).focus();
    } else {
      refresh();
    }
  }

  function refresh(refused) {
    chrome.runtime.sendMessage({ type: "status" }, (status) => {
      if (chrome.runtime.lastError || !status || !status.ok) {
        plate("확인 실패", "bad");
        $("deliver").disabled = false;
        return;
      }
      render(status);
      if (refused && paired) complain(refused);
    });
  }

  $("deliver").addEventListener("click", () => {
    if (!paired) {
      turn(true);
      return;
    }
    $("deliver").disabled = true;
    $("deliver").textContent = "전달 중";
    complain(null);
    plate("전달 중");
    feel("working");
    chrome.runtime.sendMessage({ type: "deliver" }, (result) => {
      refresh(chrome.runtime.lastError || !result ? { code: "" } : result.ok ? null : result);
    });
  });

  // 누르면 말랑하게 눌리고, 잡아당기면 볼이 늘어난다.
  $("avatar").addEventListener("pointerdown", () => $("avatar").setAttribute("pressed", ""));
  for (const name of ["pointerup", "pointercancel"]) addEventListener(name, () => $("avatar").removeAttribute("pressed"));

  $("options").addEventListener("click", () => turn(true));
  $("back").addEventListener("click", () => turn(false));
  document.addEventListener("home", () => turn(false));

  refresh();
})();
