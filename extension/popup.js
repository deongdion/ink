// 팝업 — 상태 표시와 "지금 전달" 버튼. 쿠키 값은 화면에도 저장소에도 남기지 않는다.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  // From BloubAgent/client src/platform/press.ts: a quick click still shows the press.
  const minHold = 140;

  function watchPresses() {
    document.addEventListener("pointerdown", ({ button, target }) => {
      const pressed = button === 0 && target instanceof Element ? target.closest("button:enabled") : null;
      if (!pressed) return;
      const since = performance.now();
      pressed.style.setProperty("--pressedwidth", `${pressed.offsetWidth}`);
      pressed.style.setProperty("--pressedheight", `${pressed.offsetHeight}`);
      pressed.dataset.pressed = "";
      const letGo = () => {
        removeEventListener("pointerup", letGo);
        removeEventListener("pointercancel", letGo);
        setTimeout(() => { delete pressed.dataset.pressed; }, Math.max(0, minHold - (performance.now() - since)));
      };
      addEventListener("pointerup", letGo);
      addEventListener("pointercancel", letGo);
    });
  }

  function renderStatus(status) {
    const local = status.local || {};
    const has = { NID_AUT: (local.names || []).includes("NID_AUT"), NID_SES: (local.names || []).includes("NID_SES") };
    $("aut").textContent = has.NID_AUT ? "✓" : "✗";
    $("ses").textContent = has.NID_SES ? "✓" : "✗";
    $("aut").className = "mark " + (has.NID_AUT ? "ok" : "missing");
    $("ses").className = "mark " + (has.NID_SES ? "ok" : "missing");
    $("expiry").textContent = local.expiresAt ? "만료 예정: " + local.expiresAt : "만료 시각 없음(세션 쿠키)";
    $("loginHint").classList.toggle("hidden", Boolean(local.hasLogin));

    const badge = $("badge");
    if (!status.paired) {
      badge.textContent = "페어링 필요";
      badge.className = "badge warn";
    } else if (status.lastError) {
      badge.textContent = "오류";
      badge.className = "badge bad";
    } else if (status.lastDelivery && status.lastDelivery.hasLogin) {
      badge.textContent = "전달됨";
      badge.className = "badge good";
    } else {
      badge.textContent = "대기";
      badge.className = "badge";
    }

    if (status.lastDelivery) {
      const d = status.lastDelivery;
      const at = d.at ? new Date(d.at).toLocaleString("ko-KR") : "?";
      $("delivery").textContent = `${at} · ${d.hasLogin ? "성공" : "실패"}${d.expiresAt ? " · 만료 " + d.expiresAt : ""}`;
    } else {
      $("delivery").textContent = "아직 전달한 적이 없어요.";
    }
    const err = $("error");
    if (status.lastError) {
      err.textContent = `[${status.lastError.code}] ${status.lastError.message}`;
      err.classList.remove("hidden");
    } else {
      err.classList.add("hidden");
    }
  }

  function refresh() {
    chrome.runtime.sendMessage({ type: "status" }, (status) => {
      if (!status || !status.ok) {
        $("badge").textContent = "확인 실패";
        return;
      }
      renderStatus(status);
    });
  }

  $("deliver").addEventListener("click", () => {
    $("deliver").disabled = true;
    $("deliver").textContent = "전달 중…";
    chrome.runtime.sendMessage({ type: "deliver" }, (result) => {
      $("deliver").disabled = false;
      $("deliver").textContent = "지금 전달";
      refresh();
      if (result && !result.ok) {
        const err = $("error");
        err.textContent = `[${result.code || "ERROR"}] ${result.message || "전달하지 못했습니다"}`;
        err.classList.remove("hidden");
      }
    });
  });

  $("options").addEventListener("click", () => chrome.runtime.openOptionsPage());

  watchPresses();
  refresh();
})();
