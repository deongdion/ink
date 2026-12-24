// 팝업 — 처음에는 로그인 → 연결 → 코드 → 완료를 한 화면에 하나씩, 그 뒤에는 상태만 보여 준다.
// 쿠키 값은 화면에도 저장소에도 남기지 않는다.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const every = 2000;
  const fresh = 5000;
  // 자주 보는 오류는 짧게. 나머지는 수신기가 준 말을 그대로 보여 준다.
  const words = {
    missing: "네이버에 다시 로그인하면 알아서 전달해요.",
    offline: "서버에 닿지 못했어요. 인터넷 연결을 확인해 주세요.",
    revoked: "연결이 끊겼어요. 다시 연결해 주세요."
  };
  // 온보딩의 단계. 어느 단계인지는 저장된 상태가 정하니, 팝업을 닫았다 열어도 이어진다.
  const guide = {
    login: { at: 0, state: "로그인 기다리는 중", title: "네이버에 로그인해 주세요", text: "로그인하고 이 창을 다시 열면 이어서 할 수 있어요.", next: "네이버 로그인 열기", mood: ["idle", "curious"], act: login },
    connect: { at: 1, state: "연결 대기 중", title: "이 브라우저를 연결할게요", text: "네이버 로그인 쿠키를 암호화해 ink.bloub.app에 보관해요. 연결한 에이전트가 이 로그인으로 블로그에 글을 쓸 수 있어요.", next: "연결하기", mood: ["idle", "auto"], act: connect },
    code: { at: 2, state: "에이전트 기다리는 중", title: "에이전트에게 코드를 알려 주세요", text: "시간이 지나면 새 코드로 바뀌고, 에이전트가 쓰면 저절로 넘어가요.", next: "코드 복사", mood: ["listening", "auto"], act: copy, later: true },
    stale: { at: 2, state: "코드 만료됨", title: "새 코드를 받지 못했어요", text: "앞의 코드는 시간이 지나 쓸 수 없어요.", next: "다시 받기", mood: ["idle", "sorry"], act: renew, later: true },
    done: { at: 3, state: "연결됨", title: "에이전트가 연결됐어요", text: "이제 로그인이 바뀔 때마다 알아서 전달해요.", next: "확인", mood: ["idle", "proud"], act: dismiss }
  };

  let step = "";
  let code = null;
  let busy = false;
  let stuck = false; // 새 코드를 저절로 받다가 실패했다. 이때만 단추로 다시 받게 한다.
  let told = null; // 방금 누른 것에 대한 한마디. 다음에 무언가 누를 때까지 남는다.
  let felt = "";

  // 아바타의 기분과 표정. BloubAgent/client src/agent/presence.ts 와 같은 뜻으로 쓴다.
  function feel(mood, expression) {
    const next = `${mood} ${expression || "auto"}`;
    if (felt === next) return; // 같은 표정을 다시 지으면 처음부터 되풀이된다
    felt = next;
    $("avatar").setAttribute("mood", mood);
    $("avatar").setAttribute("expression", expression || "auto");
  }

  // 아바타 아래에는 늘 블로그 별명을 둔다. 모르면 아이디라도, 연결 전이면 아무것도 두지 않는다.
  function name(status) {
    const text = status.paired ? status.nick || status.blog || "" : "";
    $("name").hidden = !text;
    $("name").textContent = text;
    $("name").title = text;
  }

  // 이름 아래에는 지금 무슨 일이 벌어지는지 적는다. 바뀌는 대로 따라 바뀐다.
  function plate(text) {
    if ($("badge").textContent !== text) $("badge").textContent = text;
  }

  function say(text, bad) {
    $("notice").hidden = !text;
    $("notice").dataset.bad = String(Boolean(bad));
    if ($("notice").textContent !== (text || "")) $("notice").textContent = text || "";
  }

  function explain(fault) {
    return words[fault.code] || fault.message || "전달하지 못했어요. 잠시 뒤 다시 해 주세요.";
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

  function left() {
    return code && code.expires ? new Date(code.expires).getTime() - Date.now() : 0;
  }

  function tick() {
    if (step !== "code") return;
    const seconds = Math.ceil(left() / 1000);
    if (seconds <= 0) {
      $("pairleft").textContent = "새 코드로 바꾸고 있어요";
      return; // 다음 refresh 가 바꾼다
    }
    $("pairleft").textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} 안에 한 번만 쓸 수 있어요`;
  }

  function where(status) {
    if (!status.paired) return status.local.valid ? "connect" : "login";
    if (!code) return "";
    if (code.claimed) return "done";
    return left() > 0 ? "code" : "stale";
  }

  // 시간이 지난 코드는 누르지 않아도 새 코드로 바꾼다. 화면은 새 코드가 올 때까지 그대로 둔다.
  function swap() {
    busy = true;
    plate("새 코드 받는 중");
    chrome.runtime.sendMessage({ type: "renew" }, (result) => {
      const failed = chrome.runtime.lastError || !result;
      busy = false;
      stuck = Boolean(failed || !result.ok);
      if (stuck && !failed) told = { text: explain(result), bad: true };
      refresh();
    });
  }

  function render(status, watched) {
    const local = status.local;
    const last = status.last;
    const fault = status.fault;
    code = status.code && status.code.value ? status.code : null;
    const next = where(status);
    if (next === "stale" && !stuck) {
      // 만료 직전에 에이전트가 썼을 수 있으니 서버에 한 번 물어본 뒤에 바꾼다.
      if (watched) swap();
      else refresh(true);
      return;
    }
    if (next !== "stale") stuck = false;
    step = next;

    const now = guide[step];
    $("guide").hidden = !now;
    $("status").hidden = Boolean(now);
    name(status);
    $("options").hidden = false;

    if (now) {
      plate(now.state);
      $("title").textContent = now.title;
      $("text").textContent = now.text;
      if (!$("next").dataset.said) $("next").textContent = now.next;
      $("next").disabled = false;
      $("later").hidden = !now.later;
      $("codebox").hidden = step !== "code";
      $("paircode").textContent = step === "code" ? code.value : "";
      $("steps").hidden = now.at > 2;
      [...$("steps").children].forEach((dot, at) => { dot.dataset.now = String(at === now.at); });
      feel(...now.mood);
      tick();
      // 연결 전에는 끊겼다는 소식만 뜻이 있다. "연결 필요" 같은 말은 화면이 이미 하고 있다.
      const news = !status.paired && fault && fault.code === "revoked" ? { text: explain(fault), bad: true } : null;
      const shown = told || news;
      say(shown && shown.text, shown && shown.bad);
      return;
    }

    $("who").textContent = !local.valid ? "로그인 필요" : status.blog || "로그인됨";
    $("expiryrow").hidden = !local.valid;
    $("expiry").textContent = local.expires ? local.expires.slice(0, 10).split("-").map(Number).join(". ") + "." : "브라우저를 닫을 때";
    $("expiry").title = local.expires || "";
    $("delivery").textContent = last ? (last.valid ? ago(last.at) : "실패") : "아직 없음";
    $("delivery").title = last && last.at ? new Date(last.at).toLocaleString("ko-KR") : "";
    $("renew").disabled = false;
    $("deliver").disabled = false;
    $("deliver").textContent = local.valid ? "지금 전달" : "네이버 로그인 열기";
    $("deliver").dataset.login = String(!local.valid);

    if (!local.valid) {
      plate("로그인 필요");
      feel("idle", "curious");
    } else if (fault || (last && !last.valid)) {
      plate("전달 안 됨");
      feel("idle", "sorry");
    } else if (last) {
      plate(Date.now() - new Date(last.at).getTime() < fresh ? "전달됨" : "대기 중"); // 저절로 전달된 것도 알린다
      feel("idle", "smile");
    } else {
      plate("대기 중");
      feel("idle");
    }
    const news = !local.valid ? { text: words.missing } : fault ? { text: explain(fault), bad: true } : null;
    const shown = told || news;
    say(shown && shown.text, shown && shown.bad);
  }

  function refresh(ask) {
    if (busy) return;
    const watch = ask === true || step === "code";
    chrome.runtime.sendMessage({ type: "status", watch: watch }, (status) => {
      if (busy) return;
      if (chrome.runtime.lastError || !status || !status.ok) {
        plate("확인 실패");
        say("상태를 읽지 못했어요. 팝업을 닫았다 다시 열어 주세요.", true);
        return;
      }
      render(status, watch);
    });
  }

  // 누른 단추를 잠그고 일이 끝나면 상태를 다시 읽는다. 실패하면 왜인지 남긴다.
  function ask(type, button, doing) {
    busy = true;
    told = null;
    say("");
    button.disabled = true;
    if (doing) button.textContent = doing;
    plate(type === "renew" ? "코드 만드는 중" : doing);
    feel("working");
    chrome.runtime.sendMessage({ type: type }, (result) => {
      const failed = chrome.runtime.lastError || !result;
      busy = false;
      if (failed) told = { text: "하지 못했어요. 잠시 뒤 다시 해 주세요.", bad: true };
      else if (!result.ok) told = { text: explain(result), bad: result.code !== "missing" };
      refresh();
    });
  }

  function login() {
    chrome.tabs.create({ url: "https://nid.naver.com/nidlogin.login" });
  }

  function connect() {
    ask("connect", $("next"), "연결 중");
  }

  function renew() {
    ask("renew", $("next"), "만드는 중");
  }

  function dismiss() {
    told = null;
    chrome.storage.local.set({ code: null }, refresh);
  }

  function copied() {
    $("next").dataset.said = "true";
    $("next").textContent = "복사했어요";
    setTimeout(() => {
      delete $("next").dataset.said;
      if (guide[step]) $("next").textContent = guide[step].next;
    }, 1500);
  }

  async function copy() {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code.value);
      copied();
    } catch (e) {
      told = { text: "복사하지 못했어요. 코드를 직접 알려 주세요.", bad: true };
      refresh();
    }
  }

  $("next").addEventListener("click", () => { if (guide[step]) guide[step].act(); });
  $("later").addEventListener("click", dismiss);
  $("renew").addEventListener("click", () => ask("renew", $("renew")));
  $("deliver").addEventListener("click", () => {
    if ($("deliver").dataset.login === "true") {
      login();
      return;
    }
    ask("deliver", $("deliver"), "전달 중");
  });

  // 화면은 이 팝업 하나뿐이다. 첫 화면과 설정이 서로 자리를 바꾼다.
  function turn(settings) {
    $("home").hidden = settings;
    $("settings").hidden = !settings;
    told = null;
    if (settings) {
      document.dispatchEvent(new Event("settings"));
      $("back").focus();
    } else {
      refresh();
    }
  }

  // 누르면 말랑하게 눌리고, 잡아당기면 볼이 늘어난다.
  $("avatar").addEventListener("pointerdown", () => $("avatar").setAttribute("pressed", ""));
  for (const name of ["pointerup", "pointercancel"]) addEventListener(name, () => $("avatar").removeAttribute("pressed"));

  $("options").addEventListener("click", () => turn(true));
  $("back").addEventListener("click", () => turn(false));
  document.addEventListener("home", () => turn(false));

  setInterval(tick, 1000);
  setInterval(refresh, every);
  // 뒤에서 저절로 전달하거나 로그인이 바뀌면 기다리지 않고 바로 보여 준다.
  if (chrome.storage.onChanged) chrome.storage.onChanged.addListener(() => refresh());
  refresh();
})();
