import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePoll, useSecondsLeft } from "./hooks";

function Countdown({ end }: { end: string }) {
  return <span>{useSecondsLeft({ expires_at: end })}</span>;
}

function Poll({ load, enabled = true }: { load: () => Promise<void> | void; enabled?: boolean }) {
  usePoll(load, 2000, enabled);
  return null;
}

describe("initial data and background refresh", () => {
  let root: Root;
  let host: HTMLDivElement;
  let hidden: boolean;

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    hidden = false;
    vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
    host = document.createElement("div");
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  function visibility(value: boolean) {
    hidden = value;
    document.dispatchEvent(new Event("visibilitychange"));
  }

  it("synchronizes all timers on return from a suspended tab without extending the hold", async () => {
    const start = Date.now();
    const end = new Date(start + 600_000).toISOString();
    await act(async () => root.render(<><Countdown end={end} /><Countdown end={end} /></>));
    const readings = () => Array.from(host.querySelectorAll("span"), node => node.textContent);
    expect(readings()).toEqual(["600", "600"]);
    act(() => visibility(true));
    vi.setSystemTime(start + 147_500);
    act(() => visibility(false));
    expect(readings()).toEqual(["453", "453"]);
    vi.setSystemTime(start + 610_000);
    act(() => { window.dispatchEvent(new Event("pageshow")); });
    expect(readings()).toEqual(["0", "0"]);
  });

  it("loads once even if a new tab starts hidden and refreshes on return", async () => {
    hidden = true;
    const load = vi.fn();
    await act(async () => root.render(<Poll load={load} />));
    expect(load).toHaveBeenCalledOnce();
    await vi.advanceTimersByTimeAsync(12000);
    expect(load).toHaveBeenCalledOnce();
    visibility(false);
    expect(load).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(2000);
    expect(load).toHaveBeenCalledTimes(3);
    visibility(true);
    await vi.advanceTimersByTimeAsync(6000);
    expect(load).toHaveBeenCalledTimes(3);
  });

  it("keeps one refresh loop if a tab returns during a pending request", async () => {
    let finish!: () => void;
    const load = vi.fn().mockReturnValueOnce(new Promise<void>(resolve => { finish = resolve; }));
    await act(async () => root.render(<Poll load={load} />));
    visibility(true);
    visibility(false);
    await vi.advanceTimersByTimeAsync(5000);
    expect(load).toHaveBeenCalledOnce();
    finish();
    await vi.advanceTimersByTimeAsync(2000);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("does not run a disabled poll or resume it after a late response", async () => {
    let finish!: () => void;
    const load = vi.fn().mockReturnValueOnce(new Promise<void>(resolve => { finish = resolve; }));
    await act(async () => root.render(<Poll load={load} enabled={false} />));
    expect(load).not.toHaveBeenCalled();
    await act(async () => root.render(<Poll load={load} />));
    await act(async () => root.render(<Poll load={load} enabled={false} />));
    finish();
    visibility(false);
    await vi.advanceTimersByTimeAsync(5000);
    expect(load).toHaveBeenCalledOnce();
  });
});
