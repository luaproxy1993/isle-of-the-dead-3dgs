// Idle UI auto-hide: after 5 s without any interaction, every HUD element fades out so the
// painting-like scene can be enjoyed undisturbed. Any touch / click / move / key brings it back.

const IDLE_MS = 5000;

export function installIdleUiAutoHide(hud: HTMLElement, isHolding: () => boolean) {
  let timer: number | null = null;
  let hidden = false;
  let pointersDown = 0;
  const finePointer = typeof matchMedia === "function" ? matchMedia("(pointer: fine)") : null;

  function clearTimer() {
    if (timer !== null) {
      window.clearTimeout(timer);
      timer = null;
    }
  }

  function schedule() {
    clearTimer();
    timer = window.setTimeout(() => {
      timer = null;
      if (pointersDown > 0 || isHolding() || document.hidden) {
        schedule();
        return;
      }
      hidden = true;
      hud.classList.add("hud-idle-hidden");
    }, IDLE_MS);
  }

  function wake() {
    if (hidden) {
      hidden = false;
      hud.classList.remove("hud-idle-hidden");
    }
    schedule();
  }

  const opts: AddEventListenerOptions = { capture: true, passive: true };
  window.addEventListener("pointerdown", (e) => {
    pointersDown++;
    // Remember pointer type for the move filter below.
    lastPointerType = e.pointerType || "mouse";
    wake();
  }, opts);
  const release = () => {
    pointersDown = Math.max(0, pointersDown - 1);
    if (pointersDown === 0) schedule();
  };
  window.addEventListener("pointerup", release, opts);
  window.addEventListener("pointercancel", release, opts);
  window.addEventListener("touchstart", wake, opts);
  window.addEventListener("touchmove", wake, opts);
  window.addEventListener("touchend", () => { if (pointersDown === 0) schedule(); }, opts);
  window.addEventListener("wheel", wake, opts);
  window.addEventListener("keydown", wake, opts);
  let lastPointerType = "mouse";
  window.addEventListener("pointermove", (e) => {
    const type = e.pointerType || lastPointerType;
    // Desktop / fine pointer: hovering counts as activity. Touch drags are covered by touchmove.
    if (type === "mouse" || type === "pen") {
      if (finePointer && !finePointer.matches && type === "mouse" && pointersDown === 0) return;
      wake();
    } else if (pointersDown > 0) {
      wake();
    }
  }, opts);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) wake();
  });

  schedule();
  return {
    isHidden: () => hidden,
    wake,
  };
}
