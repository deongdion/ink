// From BloubAgent/client src/platform/press.ts: a quick click still shows the press.
(function () {
  "use strict";
  const hold = 140;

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
})();
