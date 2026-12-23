import { afterEach, describe, expect, it, vi } from "vitest";
import { auth, me } from "./auth";

vi.mock("./sites", () => ({ paymentSite: true }));

afterEach(() => {
  auth.logout();
  sessionStorage.clear();
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("payment origin", () => {
  it("redeems a single-use ticket and keeps only the scoped session in this tab", async () => {
    const s = { token: "scope", user: { id: "buyer" }, bookingId: "order" };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json(s))
      .mockResolvedValueOnce(Response.json({ detail: "Неверный код оплаты" }, { status: 403 }))
      .mockResolvedValueOnce(Response.json({ detail: "Сеанс оплаты истёк" }, { status: 401 }));
    await auth.guest();
    expect(fetchMock).not.toHaveBeenCalled();
    await auth.exchange("single-use", "order");
    expect(fetchMock).toHaveBeenCalledWith("/api/auth/exchange", expect.objectContaining({ method: "POST", body: JSON.stringify({ ticket: "single-use" }) }));
    expect(localStorage.length).toBe(0);
    expect(JSON.parse(sessionStorage.getItem("parter.payment.v1")!)).toEqual(s);
    await expect(me.pay("order", "0000000001")).rejects.toMatchObject({ status: 403 });
    expect(auth.get()).toEqual(s);
    expect(fetchMock).toHaveBeenCalledWith("/api/bookings/order/pay", expect.objectContaining({
      method: "POST", body: JSON.stringify({ code: "0000000001" }), headers: expect.objectContaining({ Authorization: "Bearer scope" }),
    }));
    await expect(me.booking("order")).rejects.toMatchObject({ status: 401 });
    expect(auth.get()).toBeNull();
    expect(sessionStorage.getItem("parter.payment.v1")).toBeNull();
  });

  it("does not accept a ticket for another booking", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json({ token: "scope", bookingId: "other", user: {} }));
    await expect(auth.exchange("ticket", "requested")).rejects.toMatchObject({ status: 403 });
    expect(auth.get()).toBeNull();
  });
});
