import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Seat } from "./api";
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
  const onPick = vi.fn();
  const seats: Seat[] = Array.from({ length: 12 }, (_, i) => ({ id: i + 1, status: i === 1 ? "sold" : "free" }));

  function Render({ data, offline }: { data: Seat[]; offline: boolean }) {
    const [selected, setSelected] = useState<number | null>(null);
    return <Hall film={getFilm(1)} seats={data} selected={selected} onSelect={setSelected} marks={new Map()} pending={null}
      onPick={onPick} loggedIn offline={offline} />;
  }

  function render(data = seats, offline = false) {
    act(() => root.render(<Render data={data} offline={offline} />));
  }

  const chair = (id: number) => host.querySelectorAll<HTMLButtonElement>(".chair")[id - 1];
  const confirm = () => host.querySelector<HTMLButtonElement>(".stub-bottom .action-hot")!;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    root = createRoot(host);
    onPick.mockClear();
    render();
  });
  afterEach(() => {
    act(() => root.unmount());
    vi.unstubAllGlobals();
  });

  it("submits the original id only after explicit confirmation", () => {
    expect(chair(2).disabled).toBe(true);
    expect(confirm().disabled).toBe(true);
    act(() => chair(11).click());
    expect(host.querySelector(".stub-seat")?.textContent).toContain("Ряд 2 · Место 1");
    expect(onPick).not.toHaveBeenCalled();
    act(() => confirm().click());
    expect(onPick).toHaveBeenCalledExactlyOnceWith(11);
  });

  it("allows changing or removing a choice without holding a seat", () => {
    act(() => chair(1).click());
    act(() => chair(12).click());
    expect(chair(1).getAttribute("aria-pressed")).toBe("false");
    act(() => chair(12).click());
    expect(confirm().disabled).toBe(true);
    expect(onPick).not.toHaveBeenCalled();
  });

  it("clears a place taken by another visitor", () => {
    act(() => chair(1).click());
    render(seats.map(s => s.id === 1 ? { ...s, status: "held" } : s));
    expect(chair(1).disabled).toBe(true);
    expect(confirm().disabled).toBe(true);
    expect(host.querySelector(".map-alert")?.textContent).toContain("уже заняли");
    render();
    expect(confirm().disabled).toBe(true);
    expect(onPick).not.toHaveBeenCalled();
  });

  it("blocks confirmation while offline and restores it after reconnection", () => {
    act(() => chair(3).click());
    render(seats, true);
    expect(confirm().disabled).toBe(true);
    render();
    expect(confirm().disabled).toBe(false);
  });
});
