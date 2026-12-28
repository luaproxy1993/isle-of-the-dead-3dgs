// Soundtrack controller: 3-state cycle starting from the default "配乐: 死亡岛"
//   配乐: 死亡岛 (original tribute BGM + soft Styx water) → 仅水声 → 配乐: 关 → 配乐: 死亡岛
// Music is ON by default: playback is attempted as soon as the controller is created.
// Mobile browsers / WebViews usually block unmuted autoplay until the first user gesture, so if
// play() is rejected we arm a one-shot capture-phase unlock on the first pointerdown / touchstart /
// click / keydown anywhere on the page. An explicit choice on the music button cancels that unlock.

export type AudioState = "off" | "bgm" | "water";

export interface AudioController {
  readonly state: AudioState;
  readonly playing: boolean;
  readonly waitingForGesture: boolean;
  cycle: () => AudioState;
  setState: (s: AudioState) => void;
  label: () => string;
}

const NEXT: Record<AudioState, AudioState> = { bgm: "water", water: "off", off: "bgm" };
export const AUDIO_LABELS: Record<AudioState, string> = {
  off: "配乐: 关",
  bgm: "配乐: 死亡岛",
  water: "仅水声",
};

const UNLOCK_EVENTS = ["pointerdown", "touchstart", "click", "keydown"];

export function createAudioController(onChange?: (s: AudioState) => void): AudioController {
  const bgm = new Audio("./assets/toteninsel_bgm.m4a");
  const water = new Audio("./assets/ambient.m4a");
  for (const a of [bgm, water]) {
    a.loop = true;
    a.preload = "auto";
    a.setAttribute("playsinline", "");
    (a as HTMLAudioElement & { playsInline?: boolean }).playsInline = true;
  }
  bgm.volume = 0.0;
  water.volume = 0.0;

  let state: AudioState = "bgm";
  let fadeTimer: number | null = null;
  let unlockArmed = false;
  let userChose = false;

  const targets = (s: AudioState) => ({
    bgm: s === "bgm" ? 0.9 : 0,
    water: s === "bgm" ? 0.16 : s === "water" ? 0.55 : 0,
  });

  function fadeTo(s: AudioState) {
    if (fadeTimer !== null) window.clearInterval(fadeTimer);
    const t = targets(s);
    const steps = 18;
    let i = 0;
    const b0 = bgm.volume;
    const w0 = water.volume;
    fadeTimer = window.setInterval(() => {
      i++;
      const k = Math.min(1, i / steps);
      bgm.volume = Math.max(0, Math.min(1, b0 + (t.bgm - b0) * k));
      water.volume = Math.max(0, Math.min(1, w0 + (t.water - w0) * k));
      if (k >= 1) {
        if (fadeTimer !== null) window.clearInterval(fadeTimer);
        fadeTimer = null;
        if (t.bgm === 0) bgm.pause();
        if (t.water === 0) water.pause();
      }
    }, 45);
  }

  function onUnlock() {
    disarmUnlock();
    if (userChose || state === "off") return;
    startNeeded(true);
  }
  function armUnlock() {
    if (unlockArmed) return;
    unlockArmed = true;
    for (const ev of UNLOCK_EVENTS) document.addEventListener(ev, onUnlock, { capture: true, passive: true });
  }
  function disarmUnlock() {
    if (!unlockArmed) return;
    unlockArmed = false;
    for (const ev of UNLOCK_EVENTS) document.removeEventListener(ev, onUnlock, { capture: true } as EventListenerOptions);
  }

  // Starts whichever tracks the current state needs. Never leaves an unhandled rejection.
  function startNeeded(fromGesture: boolean) {
    const t = targets(state);
    const pending: Promise<unknown>[] = [];
    const tryPlay = (a: HTMLAudioElement) => {
      if (!a.paused) return;
      try {
        const p = a.play() as Promise<void> | undefined;
        if (p && typeof p.then === "function") pending.push(p);
      } catch {
        armUnlock();
      }
    };
    if (t.bgm > 0) tryPlay(bgm);
    if (t.water > 0) tryPlay(water);
    if (pending.length) {
      Promise.all(pending).then(
        () => { disarmUnlock(); onChange?.(state); },
        () => { if (!fromGesture) armUnlock(); onChange?.(state); }
      );
    }
  }

  function apply(next: AudioState, explicit: boolean) {
    if (explicit) {
      userChose = true;
      disarmUnlock();
    }
    state = next;
    if (state === "off") {
      fadeTo("off");
    } else {
      startNeeded(explicit);
      fadeTo(state);
    }
    onChange?.(state);
  }

  // If the tab goes to background, pause; resume when it returns (if music was on).
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      bgm.pause();
      water.pause();
    } else if (state !== "off") {
      if (unlockArmed) return; // still waiting for the first gesture
      startNeeded(false);
    }
  });

  // Default: 配乐: 死亡岛, attempt playback immediately.
  startNeeded(false);
  fadeTo("bgm");

  return {
    get state() { return state; },
    get playing() { return state !== "off" && (!bgm.paused || !water.paused); },
    get waitingForGesture() { return unlockArmed; },
    cycle() {
      apply(NEXT[state], true);
      return state;
    },
    setState(s: AudioState) { apply(s, true); },
    label() { return AUDIO_LABELS[state]; },
  };
}
