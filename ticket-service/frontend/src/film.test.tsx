import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { api, type Seat } from "./api";
import { auth, me } from "./auth";
import { FILMS, getFilm, nextShow } from "./cinema";
import { filmHref, loginHref, parseRoute } from "./route";

describe("film selection", () => {
  it("opens the catalog first and validates film links", () => {
    expect(parseRoute("").page).toBe("catalog");
    expect(parseRoute("#/film/99").page).toBe("catalog");
    expect(FILMS.map(film => film.id)).toEqual([1, 2, 3, 4]);
    for (const film of FILMS) {
      const hall = filmHref(film.id, 37);
      expect(parseRoute(loginHref(hall)).next).toBe(hall);
      expect(parseRoute(hall)).toMatchObject({ page: "hall", param: String(film.id), seat: 37 });
    }
  });

  it("rolls the next showing forward separately for every film", () => {
    const time = Date.parse("2026-12-22T15:00:00Z");
    expect(nextShow(time, "18:45").day).toBe("Завтра");
    expect(nextShow(time, "21:15").day).toBe("Сегодня");
  });

  it("sends the chosen film and the original seat id together", async () => {
    const request = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(Response.json({ token: "test-session", user: { username: "test" } }))
      .mockResolvedValueOnce(Response.json([]))
      .mockResolvedValueOnce(Response.json({ id: "test-booking", film_id: 3, seat_id: 37 }, { status: 201 }));
    try {
      await auth.login("test", "test-only");
      await api.seats(3);
      await me.reserve(37, 3);
      expect(request.mock.calls[1][0]).toBe("/seats?film_id=3");
      const [path, options] = request.mock.calls[2];
      expect(path).toBe("/api/bookings");
      expect(JSON.parse(String(options?.body))).toEqual({ film_id: 3, seat_id: 37 });
    } finally {
      auth.logout();
      request.mockRestore();
    }
  });
});

describe("film navigation", () => {
  let root: Root;
  let host: HTMLDivElement;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    host = document.createElement("div");
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    auth.logout();
    sessionStorage.clear();
    history.replaceState(null, "", "#/");
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function navigate(hash: string) {
    await act(async () => {
      history.replaceState(null, "", hash);
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
  }

  it("marks a held seat as mine only in the film I booked", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json({ token: "session", user: { username: "viewer", role: "buyer" } }));
    await auth.login("viewer", "test-only");
    vi.spyOn(auth, "refresh").mockResolvedValue();
    vi.spyOn(api, "seats").mockResolvedValue([{ id: 1, status: "held" }]);
    vi.spyOn(me, "bookings").mockResolvedValue({
      cancel_window_seconds: 1200,
      bookings: [{
        id: "mine", seat_id: 1, film_id: 4, status: "held", refunded_payment: false,
        created_at: new Date().toISOString(), expires_at: new Date(Date.now() + 300000).toISOString(),
        paid_at: null, cancelled_at: null,
      }],
    });
    history.replaceState(null, "", filmHref(4));
    await act(async () => root.render(<App />));
    expect(host.querySelector(".chair-mine-held")).not.toBeNull();
    expect(host.querySelector(".hold-clock")?.getAttribute("href")).toBe("#/checkout/mine");
    await navigate(filmHref(1));
    expect(host.querySelector(".hold-clock")).toBeNull();
    expect(host.querySelector(".chair-mine-held")).toBeNull();
    expect(host.querySelector<HTMLButtonElement>(".chair-held")?.disabled).toBe(true);
  });

  it("discards late seat data from the previous film and clears the selection", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json({ token: "session", user: { id: "test", username: "viewer", role: "buyer" } }));
    await auth.login("viewer", "test-only");
    vi.spyOn(auth, "refresh").mockResolvedValue();
    const booking = {
      id: "a", seat_id: 1, film_id: 2, status: "held" as const, refunded_payment: false,
      created_at: new Date().toISOString(), expires_at: new Date(Date.now() + 600000).toISOString(),
      paid_at: null, cancelled_at: null,
    };
    const reserve = vi.spyOn(me, "reserve").mockResolvedValue(booking);
    vi.spyOn(me, "bookings").mockImplementation(async () => ({
      bookings: reserve.mock.calls.length ? [booking] : [], cancel_window_seconds: 1200,
    }));
    let complete!: (seats: Seat[]) => void;
    const slow = new Promise<Seat[]>(done => { complete = done; });
    const load = vi.spyOn(api, "seats")
      .mockReturnValueOnce(slow)
      .mockResolvedValue([{ id: 1, status: "free" }]);
    history.replaceState(null, "", filmHref(1));
    await act(async () => root.render(<App />));
    await navigate(filmHref(2));
    expect(load).toHaveBeenLastCalledWith(2);
    const chair = () => host.querySelector<HTMLButtonElement>(".chair")!;
    expect(reserve).not.toHaveBeenCalled();
    await act(async () => chair().click());
    expect(reserve).toHaveBeenCalledExactlyOnceWith(1, 2);
    expect(chair().getAttribute("aria-pressed")).toBe("true");
    await act(async () => complete([{ id: 1, status: "sold" }]));
    expect(chair().disabled).toBe(false);
    expect(host.querySelector(".stub-film strong")?.textContent).toBe(getFilm(2).title);
    expect(host.querySelector(".stub-bottom .action-hot")?.textContent).toBe("Получить код");
    await navigate(filmHref(3));
    expect(chair().getAttribute("aria-pressed")).toBe("false");
    expect(host.querySelector(".stub-film strong")?.textContent).toBe(getFilm(3).title);
    await navigate(filmHref(2, 1));
    expect(reserve).toHaveBeenCalledOnce();
    expect(chair().getAttribute("aria-pressed")).toBe("true");
  });
});
