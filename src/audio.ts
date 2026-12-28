// Soundtrack controller: 3-state cycle  配乐: 关 → 配乐: 死亡岛 (BGM + soft water) → 仅水声 → 关
// Uses plain <audio> elements; play() is invoked synchronously inside the click gesture so
// mobile Chrome (Android) and iOS Safari unlock playback on the first tap.

export type AudioState = "off" | "bgm" | "water";

export interface AudioController {
  readonly state: AudioState;
  cycle: () => AudioState;
  setState: (s: AudioState) => void;
  label: () => string;
}

const NEXT: Record<AudioState, AudioState> = { off: "bgm", bgm: "water", water: "off" };
export const AUDIO_LABELS: Record<AudioState, string> = {
  off: "配乐: 关",
  bgm: "配乐: 死亡岛",
  water: "仅水声",
};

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

  let state: AudioState = "off";
  let fadeTimer: number | null = null;
  let unlocked = false;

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

  function safePlay(a: HTMLAudioElement) {
    const p = a.play();
    if (p && typeof p.catch === "function") p.catch(() => { /* blocked until next gesture */ });
  }

  function apply(next: AudioState, fromGesture: boolean) {
    state = next;
    const t = targets(state);
    if (state === "off") {
      fadeTo("off");
    } else {
      // Start playback synchronously within the user gesture (required by mobile autoplay policies).
      if (t.bgm > 0 && bgm.paused) {
        if (fromGesture && !unlocked) bgm.volume = 0;
        safePlay(bgm);
      }
      if (t.water > 0 && water.paused) {
        if (fromGesture && !unlocked) water.volume = 0;
        safePlay(water);
      }
      if (fromGesture) unlocked = true;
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
      const t = targets(state);
      if (t.bgm > 0) safePlay(bgm);
      if (t.water > 0) safePlay(water);
    }
  });

  return {
    get state() { return state; },
    cycle() {
      apply(NEXT[state], true);
      return state;
    },
    setState(s: AudioState) { apply(s, true); },
    label() { return AUDIO_LABELS[state]; },
  };
}
