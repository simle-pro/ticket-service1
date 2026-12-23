import { useEffect, useRef, useSyncExternalStore } from "react";
import { secondsLeft, serverNow, type Booking } from "./api";

// The first load must work even if Safari opens the page in a background tab.
// Only periodic refreshes pause while hidden.
// `restart` changing runs fn at once (e.g. after an action that changed the data).
export function usePoll(fn: () => Promise<void> | void, ms: number, enabled = true, restart: number | string = 0): void {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let running = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      if (stopped || running) return;
      running = true;
      try {
        await ref.current();
      } catch {
        // the caller shows its own errors
      } finally {
        running = false;
        if (!stopped && !document.hidden) timer = setTimeout(tick, ms);
      }
    };
    void tick();
    const onVisibilityChange = () => {
      clearTimeout(timer);
      if (!document.hidden) void tick();
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [ms, enabled, restart]);
}

// One clock for the header, the seat picker (including 3D) and checkout.
// On waking from the background, recompute from the deadline instead of replaying missed ticks.
const listeners = new Set<() => void>();
let clock: ReturnType<typeof setInterval> | undefined;
function refreshClock() {
  for (const listener of listeners) listener();
}

function subscribeClock(listener: () => void) {
  listeners.add(listener);
  if (listeners.size === 1) {
    clock = setInterval(refreshClock, 250);
    document.addEventListener("visibilitychange", refreshClock);
    window.addEventListener("pageshow", refreshClock);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) {
      clearInterval(clock);
      document.removeEventListener("visibilitychange", refreshClock);
      window.removeEventListener("pageshow", refreshClock);
    }
  };
}

export function useSecondsLeft(hold: Pick<Booking, "expires_at">): number {
  return useSyncExternalStore(subscribeClock, () => secondsLeft(hold));
}

export function useTick(ms = 250): number {
  return useSyncExternalStore(subscribeClock, () => Math.floor(serverNow() / ms));
}
