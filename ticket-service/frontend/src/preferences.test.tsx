import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { Catalog } from "./components/Catalog";
import { PaymentApp } from "./PaymentApp";
import { ApiError, api } from "./api";
import { auth, me, type MyBooking } from "./auth";
import { cinemaDate, getFilm, nextShow, receiptDateTime, seatLabel } from "./cinema";
import { tr } from "./i18n";
import { phrases } from "./locales";
import { payError, STATUS_LABEL } from "./messages";
import { preferences, readPreferenceHash, setPreferences, withPreferences } from "./preferences";
import { paymentHref, takeHandoff } from "./sites";

const id = "48a3d913-799e-4c08-8e65-a5c3f0ae14f7";

afterEach(() => {
  auth.logout();
  setPreferences({ lang: "ru", winter: true });
  history.replaceState(null, "", "#/");
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("language and winter preferences", () => {
  it("has two translations for every phrase, preserving all substitutions", () => {
    const placeholders = (text: string) => (text.match(/\{\d+\}/g) ?? []).sort();
    for (const [source, pair] of Object.entries(phrases)) {
      expect(pair).toHaveLength(2);
      for (const text of pair) {
        expect(text.trim()).not.toBe("");
        expect(placeholders(text)).toEqual(placeholders(source));
      }
      expect(pair[1]).not.toMatch(/\p{Script=Cyrillic}/u);
    }
  });

  it("localizes films, seat numbers, errors and dates including the new year in Dushanbe", () => {
    const time = Date.parse("2026-12-31T15:30:00Z");
    const film = getFilm(1);
    expect(film.title).toBe("Орбита");
    expect(STATUS_LABEL.paid).toBe("Оплачено");
    setPreferences({ lang: "tg" });
    expect(film.title).toBe("Мадор");
    expect(seatLabel(37)).toBe("Қатор 4 · Ҷой 7");
    expect(cinemaDate(time, true)).toBe("31 декабр 2026");
    expect(nextShow(time)).toEqual({ day: "Пагоҳ", date: "1 январ" });
    expect(tr("Свободно {0} из {1}", 2, 3)).toBe("Аз 3 ҷой 2 ҷой озод аст");
    expect(payError(new ApiError(403, "wrong"))).toMatch(/Рамз нодуруст/);
    setPreferences({ lang: "en" });
    expect(film.title).toBe("Orbit");
    expect(nextShow(time)).toEqual({ day: "Tomorrow", date: "1 January" });
    expect(STATUS_LABEL.paid).toBe("Paid");
    expect(tr("Профиль {0}", "$&")).toBe("Profile of $&");
  });

  it("keeps Dushanbe dates and 24-hour time even on WebViews without Tajik locale data", () => {
    const midnight = "2026-12-31T19:03:05Z";
    for (const lang of ["tg", "ru", "en"] as const) {
      setPreferences({ lang });
      expect(receiptDateTime(midnight)).toBe(lang === "en" ? "01/01/2027, 00:03:05" : "01.01.2027, 00:03:05");
      expect(receiptDateTime("2026-12-23T13:44:45Z")).toBe(lang === "en" ? "23/12/2026, 18:44:45" : "23.12.2026, 18:44:45");
    }
  });

  it("uses only the fragment for presentation options and leaves a one-use ticket for the exchange", () => {
    setPreferences({ lang: "tg", winter: false });
    const link = new URL(paymentHref(id, "one-use+/="));
    expect(link.search).toBe("");
    expect(link.hash).toContain("lang=tg&winter=0");
    setPreferences({ lang: "en", winter: true });
    history.replaceState(null, "", link.hash);
    readPreferenceHash();
    expect(preferences()).toEqual({ lang: "tg", winter: false });
    expect(takeHandoff()).toEqual({ id, ticket: "one-use+/=" });
    expect(location.hash).toBe("#/checkout/" + id);
    expect(localStorage.getItem("parter.preferences.v1")).not.toContain("one-use");
    history.replaceState(null, "", withPreferences("#/film/3?seat=37"));
    setPreferences({ lang: "ru", winter: true });
    readPreferenceHash();
    expect(location.hash).toBe("#/film/3?seat=37");
    expect(preferences()).toEqual({ lang: "tg", winter: false });
  });

  it("ignores unsupported options and works if storage is blocked", () => {
    history.replaceState(null, "", "#/my?lang=invalid&winter=invalid");
    readPreferenceHash();
    expect(location.hash).toBe("#/my");
    expect(preferences()).toEqual({ lang: "ru", winter: true });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("disabled"); });
    setPreferences({ lang: "en", winter: false });
    expect(tr("Зимний режим")).toBe("Winter mode");
    expect(preferences().winter).toBe(false);
  });
});

describe("display controls", () => {
  let root: Root;
  let host: HTMLDivElement;
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    host = document.createElement("div");
    root = createRoot(host);
  });
  afterEach(() => { act(() => root.unmount()); });

  function language(value: string) {
    const select = host.querySelector("select")!;
    act(() => {
      select.value = value;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }

  it("offers the same Android download in each catalog language", async () => {
    await act(async () => root.render(<Catalog />));
    for (const [lang, title] of [["ru", "Скачать APK"], ["tg", "Боргирии APK"], ["en", "Download APK"]] as const) {
      act(() => setPreferences({ lang }));
      const apk = host.querySelector<HTMLAnchorElement>("a[download]");
      expect(apk?.textContent).toBe(title);
      expect(apk?.download).toBe("Parter.apk");
      expect(apk?.href).toBe("https://student7.softclub.tj/Parter.apk");
    }
  });

  it("switches the payment screen and removes all snow without reloading", async () => {
    await act(async () => root.render(<PaymentApp />));
    expect(host.querySelector(".snowfall")?.getAttribute("aria-hidden")).toBe("true");
    expect(host.querySelectorAll("option")).toHaveLength(3);
    language("tg");
    expect(document.documentElement.lang).toBe("tg");
    expect(host.querySelector("h1")!.textContent).toBe("Пардохти чипта");
    expect(document.title).toBe("Пардохти чипта · Партер");
    act(() => host.querySelector<HTMLButtonElement>(".snow-switch")!.click());
    expect(host.querySelector(".snowfall")).toBeNull();
    expect(host.querySelector(".snow-switch")?.getAttribute("aria-pressed")).toBe("false");
    language("en");
    expect(host.querySelector("h1")!.textContent).toBe("Ticket payment");
    expect(JSON.parse(localStorage.getItem("parter.preferences.v1")!)).toEqual({ lang: "en", winter: false });
  });

  it("retains the selected chair on a conflict, then moves once and releases only the new hold", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json({
      token: "guest", user: { id: "local", username: "local", role: "buyer", guest: true },
    }));
    await auth.guest();
    vi.spyOn(auth, "refresh").mockResolvedValue();
    vi.spyOn(me, "wallet").mockResolvedValue({ balance: 500, amount: 100, currency: "TJS", last4: "7788", is_demo: true });
    const first: MyBooking = {
      id, film_id: 1, seat_id: 1, status: "held", created_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 537000).toISOString(), paid_at: null, cancelled_at: null, refunded_payment: false,
    };
    const other = { ...first, id: "other", seat_id: 2 };
    let current: MyBooking | null = null;
    vi.spyOn(me, "bookings").mockImplementation(async () => ({
      bookings: current ? [current] : [], cancel_window_seconds: 1200,
    }));
    vi.spyOn(api, "seats").mockImplementation(async () => [1, 2].map(seat => ({
      id: seat, status: current?.seat_id === seat ? "held" : "free",
    })));
    const reserve = vi.spyOn(me, "reserve").mockImplementationOnce(async () => current = first)
      .mockRejectedValueOnce(new ApiError(409, "conflict")).mockImplementationOnce(async () => current = other);
    const release = vi.spyOn(me, "release").mockImplementation(async () => {
      current = null;
      return { ...other, status: "cancelled" };
    });
    history.replaceState(null, "", "#/film/1");
    await act(async () => root.render(<App />));
    const seat = (index: number) => host.querySelectorAll<HTMLButtonElement>(".chair")[index];
    expect(host.querySelector("[role=timer]")).toBeNull();
    await act(async () => { seat(0).click(); seat(1).click(); });
    expect(reserve).toHaveBeenCalledExactlyOnceWith(1, 1);
    language("en");
    expect(host.querySelector(".stub-seat")?.textContent).toContain("Row 1 · Seat 1");
    expect(host.querySelector("[role=timer]")?.textContent).toMatch(/^8:5/);
    await act(async () => seat(1).click());
    expect(reserve).toHaveBeenLastCalledWith(2, 1, id);
    expect(host.querySelector(".toast")?.textContent).toContain("Someone just took this seat");
    expect(seat(0).getAttribute("aria-pressed")).toBe("true");
    await act(async () => seat(1).click());
    expect(seat(1).getAttribute("aria-pressed")).toBe("true");
    expect(host.querySelector("[role=timer]")?.textContent).toMatch(/^8:5/);
    expect(reserve).toHaveBeenCalledTimes(3);
    await act(async () => host.querySelector<HTMLButtonElement>(".mobile-release")!.click());
    expect(release).toHaveBeenCalledExactlyOnceWith("other");
    expect(host.querySelector("[role=timer]")).toBeNull();
    expect(sessionStorage.getItem("parter.selection.local.1")).toBeNull();
  });
});
