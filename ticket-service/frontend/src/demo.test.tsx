import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { ApiError, api, type Booking, type Wallet } from "./api";
import { auth, me } from "./auth";
import { CheckoutPage } from "./components/CheckoutPage";
import { passed, RacePage } from "./components/RacePage";
import { WalletButton, WalletProvider } from "./components/Wallet";
import { paymentHref, takeHandoff } from "./sites";
import { setPreferences } from "./preferences";

const id = "295efcbf-8000-4bee-b77d-260d50ea12bc";
const code = "0123456789";
const guest = { token: "guest-test", user: { id: "viewer", username: "Guest", guest: true, role: "buyer" } };
const card: Wallet = { balance: 500, amount: 100, currency: "TJS", last4: "0123", is_demo: true };
const held: Booking = { id, seat_id: 7, film_id: 3, status: "held", expires_at: new Date(Date.now() + 299_000).toISOString(), payment_code: code };
const result = {
  attempts: 300, reserved: 1, paid: 1, conflicts: 299, errors: 0, duration_ms: 615, seat_id: 1,
  seat_sold: true, winner: 213, first_arrival: 213, debits: 1,
  delays_ms: Array.from({ length: 300 }, (_, i) => i === 212 ? 11 : 17 + i),
};

describe("guest cinema", () => {
  let root: Root;
  let host: HTMLDivElement;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    auth.logout();
    setPreferences({ lang: "ru", winter: true });
    localStorage.clear();
    sessionStorage.clear();
    history.replaceState(null, "", "#/");
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  async function click(selector: string) {
    await act(async () => { host.querySelector<HTMLButtonElement>(selector)!.click(); });
  }

  function type(value: string) {
    const input = host.querySelector("input")!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }

  it("creates a single guest session, then reserves the selected seat without registration", async () => {
    const calls = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json(guest));
    await Promise.all([auth.guest(), auth.guest()]);
    expect(calls).toHaveBeenCalledExactlyOnceWith("/api/auth/guest", expect.objectContaining({ method: "POST" }));
    vi.spyOn(auth, "refresh").mockResolvedValue();
    vi.spyOn(me, "bookings").mockImplementation(async () => ({
      bookings: reserve.mock.calls.length ? [{
        ...held, refunded_payment: false, paid_at: null, cancelled_at: null, created_at: new Date().toISOString(),
      }] : [],
      cancel_window_seconds: 1200,
    }));
    vi.spyOn(me, "wallet").mockResolvedValue(card);
    vi.spyOn(me, "booking").mockResolvedValue(held);
    vi.spyOn(api, "seats").mockResolvedValue([{ id: 7, status: "free" }]);
    const reserve = vi.spyOn(me, "reserve").mockResolvedValue(held);
    history.replaceState(null, "", "#/film/3");
    await act(async () => root.render(<App />));
    expect(host.querySelector(".wallet-button")?.textContent).toContain("500");
    expect(reserve).not.toHaveBeenCalled();
    await click(".chair");
    expect(reserve).toHaveBeenCalledExactlyOnceWith(7, 3);
    expect(location.hash).toBe("#/film/3");
    expect(host.querySelector(".seat-clock")?.textContent).toMatch(/^4:5/);
    expect(sessionStorage.getItem("parter.selection.viewer.3")).toBe(id);
    await click(".stub-bottom .action-hot");
    expect(reserve).toHaveBeenCalledExactlyOnceWith(7, 3);
    expect(location.hash).toBe(`#/checkout/${id}`);
    await act(async () => window.dispatchEvent(new HashChangeEvent("hashchange")));
    expect(host.querySelector<HTMLInputElement>(".copy-code input")?.value).toBe(code);
    expect(localStorage.getItem("partner.session.v1")).not.toContain(code);
  });

  it("copies only the digits and exchanges a URL fragment exactly once", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    vi.spyOn(me, "booking").mockResolvedValue(held);
    await act(async () => root.render(<CheckoutPage id={id} paymentStep={false} />));
    await click(".copy-code button");
    expect(writeText).toHaveBeenCalledExactlyOnceWith(code);
    expect(host.textContent).toContain("Скопировано");
    const url = new URL(paymentHref(id, "single-use-key"));
    expect(url.origin).toBe("https://student8.softclub.tj");
    expect(url.search).toBe("");
    expect(url.href).not.toContain(code);
    history.replaceState(null, "", url.hash);
    expect(takeHandoff()).toEqual({ id, ticket: "single-use-key" });
    expect(location.hash).toBe(`#/checkout/${id}`);
    expect(takeHandoff()).toBeNull();
  });

  it("rejects incomplete codes, handles a wrong code and shows a saved printable receipt after success", async () => {
    const read = vi.spyOn(me, "booking").mockResolvedValue({ ...held, payment_code: null });
    const pay = vi.spyOn(me, "pay").mockRejectedValueOnce(new ApiError(403, "Неверный код")).mockResolvedValue(held);
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    await act(async () => root.render(<CheckoutPage id={id} paymentStep />));
    expect(host.textContent).not.toContain(code);
    type("12345");
    await click(".payment-form button");
    expect(pay).not.toHaveBeenCalled();
    type("0000000000");
    await click(".payment-form button");
    expect(host.querySelector("[role=alert]")?.textContent).toContain("Код не подошёл");
    const receipt = { amount: 100, currency: "TJS", payment_id: "saved-payment", booking_id: id, last4: "9876", paid_at: new Date().toISOString() };
    read.mockResolvedValue({ ...held, payment_code: null, status: "paid", receipt });
    type("01234 56789");
    await click(".payment-form button");
    expect(pay).toHaveBeenLastCalledWith(id, code);
    expect(host.textContent).toContain("Билет оплачен");
    expect(host.querySelector(".receipt")?.textContent).toContain("saved-payment");
    expect(host.querySelector(".receipt")?.textContent).toContain("9876");
    expect(host.querySelector(".payment-form")).toBeNull();
    await click(".checkout-actions button");
    expect(print).toHaveBeenCalledOnce();
  });

  it("reuses the top-up request ID when retrying a network error", async () => {
    // jsdom exposes the dialog element but has no top-layer implementation.
    HTMLDialogElement.prototype.showModal = vi.fn();
    HTMLDialogElement.prototype.close = vi.fn();
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json(guest));
    await auth.guest();
    vi.spyOn(me, "wallet").mockResolvedValue(card);
    const topUp = vi.spyOn(me, "topUp").mockRejectedValueOnce(new ApiError(0, "network")).mockResolvedValue({ ...card, balance: 800 });
    await act(async () => root.render(<WalletProvider><WalletButton /></WalletProvider>));
    await click(".wallet-button");
    await click(".top-up-options button:nth-child(2)");
    await click(".card-dialog .btn--primary");
    await click(".card-dialog .btn--primary");
    expect(topUp.mock.calls[0][0]).toBe(300);
    expect(topUp.mock.calls[0][1]).toMatch(/^[\da-f-]{36}$/);
    expect(topUp.mock.calls[0]).toEqual(topUp.mock.calls[1]);
    expect(host.querySelector(".wallet-button")?.textContent).toContain("800");
  });

  it("uses measured race results and never passes a double sale", async () => {
    const race = vi.spyOn(me, "race").mockResolvedValue(result);
    await act(async () => root.render(<RacePage />));
    expect(race).not.toHaveBeenCalled();
    await click(".race-report button");
    expect(race).toHaveBeenCalledOnce();
    expect(host.querySelectorAll(".race-dots i")).toHaveLength(300);
    expect(host.querySelectorAll('[data-winner="true"]')).toHaveLength(1);
    expect(host.textContent).toContain("615 мс");
    expect(host.querySelector(".race-arrivals")?.textContent).toContain("№ 213 · 11 мс");
    expect(host.querySelector(".race-arrivals")?.textContent).toContain("№ 1 · 17 мс");
    expect(host.querySelector<HTMLButtonElement>(".race-report button")?.disabled).toBe(true);
    await click(".race-report button");
    expect(race).toHaveBeenCalledOnce();
    expect(host.textContent).toContain("Победитель № 213");
    expect(passed({ ...result, reserved: 2, paid: 2, conflicts: 298 })).toBe(false);
    expect(passed({ ...result, errors: 1 })).toBe(false);
    expect(passed({ ...result, seat_sold: false })).toBe(false);
    expect(passed({ ...result, debits: 2 })).toBe(false);
    expect(passed({ ...result, first_arrival: 1 })).toBe(false);
    expect(passed({ ...result, first_arrival: 1, winner: 1 })).toBe(false);
    expect(passed({ ...result, delays_ms: result.delays_ms.slice(1) })).toBe(false);
    expect(passed({ ...result, delays_ms: Array(300).fill(12) })).toBe(false);
    act(() => setPreferences({ lang: "tg" }));
    act(() => root.render(<RacePage />));
    expect(host.textContent).toContain("Ғолиб № 213");
    expect(host.textContent).toContain("Як чипта фурӯхта шуд");
    act(() => setPreferences({ lang: "en" }));
    act(() => root.render(<RacePage />));
    expect(host.textContent).toContain("Winner #213");
    expect(host.textContent).toContain("One ticket sold");
    expect(race).toHaveBeenCalledOnce();
  });

  it("does not report a winner if a later request won or the API is busy", async () => {
    const race = vi.spyOn(me, "race").mockRejectedValueOnce(new ApiError(0, "offline"))
      .mockRejectedValueOnce(new ApiError(429, "in progress"));
    await act(async () => root.render(<RacePage />));
    await click(".race-report button");
    expect(host.querySelector("[role=alert]")?.textContent).toContain("Не удалось");
    await click(".race-report button");
    expect(race).toHaveBeenCalledTimes(2);
    expect(host.querySelector("[role=alert]")?.textContent).toContain("уже идёт");
    expect(host.querySelector(".race-ok")).toBeNull();
    expect(host.querySelector<HTMLButtonElement>(".race-report button")?.disabled).toBe(true);
  });

  it("does not paint a green winner if the first arrival failed to get the seat", async () => {
    vi.spyOn(me, "race").mockResolvedValue({ ...result, winner: 1 });
    await act(async () => root.render(<RacePage />));
    await click(".race-report button");
    expect(host.querySelector(".race-issue")).not.toBeNull();
    expect(host.querySelector('[data-winner="true"]')).toBeNull();
  });
});
