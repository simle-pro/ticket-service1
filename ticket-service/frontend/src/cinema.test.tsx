import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Seat, Booking } from "./api";
import { getFilm, nextShow, seatLabel } from "./cinema";
import { Hall } from "./components/Hall";

describe("cinema seats", () => {
  it("matches the API id across the aisle and between rows", () => {
    expect([5, 6, 10, 11, 100].map(seatLabel)).toEqual([
      "Ряд 1 · Место 5", "Ряд 1 · Место 6", "Ряд 1 · Место 10", "Ряд 2 · Место 1", "Ряд 10 · Место 10",
    ]);
  });

  it("advances the demo date at 20:30 in Dushanbe", () => {
    expect(nextShow(Date.parse("2026-12-31T15:29:59Z"))).toEqual({ day: "Сегодня", date: "31 декабря" });
    expect(nextShow(Date.parse("2026-12-31T15:30:00Z"))).toEqual({ day: "Завтра", date: "1 января" });
  });
});

describe("reservation", () => {
  let host: HTMLDivElement;
  let root: Root;
  const onSelect = vi.fn();
  const onContinue = vi.fn();
  const seats: Seat[] = Array.from({ length: 12 }, (_, i) => ({ id: i + 1, status: i === 1 ? "sold" : "free" }));

  const held: Booking = {
    id: "hold", film_id: 1, seat_id: 11, status: "held", expires_at: new Date(Date.now() + 600_000).toISOString(),
  };
  function render(hold: Booking | null = null, offline = false, pending: number | null = null) {
    const data = seats.map(s => s.id === hold?.seat_id ? { ...s, status: "held" as const } : s);
    act(() => root.render(<Hall film={getFilm(1)} seats={data} hold={hold} onSelect={onSelect}
      marks={hold ? new Map([[hold.seat_id, "mine-held"]]) : new Map()} pending={pending}
      onContinue={onContinue} offline={offline} />));
  }

  const chair = (id: number) => host.querySelectorAll<HTMLButtonElement>(".chair")[id - 1];
  const confirm = () => host.querySelector<HTMLButtonElement>(".stub-bottom .action-hot")!;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    root = createRoot(host);
    onSelect.mockClear();
    onContinue.mockClear();
    render();
  });
  afterEach(() => {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  });

  it("requests a hold on the first click, then shows the same server clock on desktop and mobile", () => {
    expect(chair(2).disabled).toBe(true);
    expect(confirm().disabled).toBe(true);
    expect(host.querySelector("[role=timer]")).toBeNull();
    act(() => chair(11).click());
    expect(onSelect).toHaveBeenCalledExactlyOnceWith(11);
    render(held);
    expect(host.querySelector(".stub-seat")?.textContent).toContain("Ряд 2 · Место 1");
    const timers = Array.from(host.querySelectorAll("[role=timer]"), node => node.textContent);
    expect(timers).toHaveLength(2);
    expect(timers[0]).toMatch(/^(10:00|9:59)$/);
    expect(timers[1]).toBe(timers[0]);
    act(() => confirm().click());
    expect(onContinue).toHaveBeenCalledOnce();
    expect(onSelect).toHaveBeenCalledOnce();
  });

  it("allows changing a held seat or explicitly releasing it", () => {
    render(held);
    expect(chair(11).getAttribute("aria-pressed")).toBe("true");
    act(() => chair(12).click());
    expect(onSelect).toHaveBeenCalledExactlyOnceWith(12);
    act(() => host.querySelector<HTMLButtonElement>(".mobile-release")!.click());
    expect(onSelect).toHaveBeenLastCalledWith(null);
    expect(onContinue).not.toHaveBeenCalled();
  });

  it("blocks a second choice and checkout while reserving", () => {
    render(null, false, 1);
    expect(chair(1).getAttribute("aria-pressed")).toBe("true");
    expect(chair(12).disabled).toBe(true);
    expect(confirm().disabled).toBe(true);
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("preserves the timer and locks the seat map while offline", () => {
    render(held, true);
    expect(host.querySelector("[role=timer]")).not.toBeNull();
    expect(chair(3).disabled).toBe(true);
    expect(confirm().disabled).toBe(true);
    render(held);
    expect(confirm().disabled).toBe(false);
  });
});
