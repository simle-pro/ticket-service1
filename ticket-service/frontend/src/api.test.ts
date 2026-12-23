import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, formatClock, request, resetClockOffset, secondsLeft, serverNow, updateClockOffset } from "./api";
import { payError, reserveError, resetError, seatsWord } from "./messages";

function reply(status: number, body: unknown, date?: string) {
  const headers = new Headers(date ? { Date: date } : {});
  return new Response(body === undefined ? "" : JSON.stringify(body), { status, headers });
}

afterEach(() => {
  vi.restoreAllMocks();
  resetClockOffset();
});

describe("api client", () => {
  it("sends the seat id as JSON and returns the booking", async () => {
    const booking = { id: "b1", seat_id: 7, status: "held", expires_at: "2027-01-01T00:05:00Z" };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(reply(201, booking));
    await expect(request("POST", "/bookings", { seat_id: 7 })).resolves.toEqual(booking);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/bookings");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ seat_id: 7 });
  });

  it("turns error answers into ApiError with the detail", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(reply(409, { detail: "Seat already occupied" }));
    await expect(request("POST", "/bookings", { seat_id: 7 })).rejects.toMatchObject({ status: 409, detail: "Seat already occupied" });
  });

  it("reports a network failure as status 0", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api.seats()).rejects.toMatchObject({ status: 0 });
  });

  it("sends extra headers", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(reply(200, { status: "ok" }));
    await request("POST", "/api/admin/reset", { seats: 100, hold_seconds: 300 }, { Authorization: "Bearer t" });
    const init = fetchMock.mock.calls[0][1];
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer t");
    expect(JSON.parse(String(init?.body))).toEqual({ seats: 100, hold_seconds: 300 });
  });
});

describe("time", () => {
  it("follows the server clock from the Date header", () => {
    const now = Date.now();
    updateClockOffset(new Date(now + 60_000).toUTCString(), now, now);
    expect(serverNow() - Date.now()).toBeGreaterThan(59_000);
    expect(serverNow() - Date.now()).toBeLessThan(61_500);
  });

  it("counts seconds left and never goes below zero", () => {
    const now = Date.parse("2027-01-01T00:00:00Z");
    expect(secondsLeft({ expires_at: "2027-01-01T00:05:00Z" }, now)).toBe(300);
    expect(secondsLeft({ expires_at: "2027-01-01T00:04:59.600Z" }, now)).toBe(300);
    expect(secondsLeft({ expires_at: "2027-01-01T00:00:00.400Z" }, now)).toBe(1);
    expect(secondsLeft({ expires_at: "2027-01-01T00:00:00Z" }, now)).toBe(0);
    expect(secondsLeft({ expires_at: "2026-12-31T23:59:00Z" }, now)).toBe(0);
    expect(secondsLeft({ expires_at: "garbage" }, now)).toBe(0);
  });

  it("uses the precise booking clock even after receiving a stale Date header", async () => {
    const server = Date.parse("2027-01-01T00:00:00.753Z");
    const local = server - 120_000;
    vi.spyOn(Date, "now").mockReturnValue(local);
    vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json({}, {
      headers: { Date: new Date(server - 1500).toUTCString(), "X-Server-Time-Ms": String(server) },
    }));
    await request("GET", "/api/me/bookings");
    expect(serverNow()).toBe(server);
    updateClockOffset(new Date(server - 1500).toUTCString(), local, local);
    expect(serverNow()).toBe(server);
    updateClockOffset(null, local, local + 300, String(server + 250));
    expect(serverNow()).toBe(server);
  });

  it("never shows 10:01 and leaves the last second available up to expiry", () => {
    const seat = { expires_at: "2027-01-01T00:10:00.000Z" };
    const now = Date.parse(seat.expires_at) - 600_000;
    expect(formatClock(secondsLeft(seat, now - 750))).toBe("10:00");
    expect(formatClock(secondsLeft(seat, now + 999))).toBe("10:00");
    expect(formatClock(secondsLeft(seat, now + 1000))).toBe("9:59");
    expect(formatClock(secondsLeft(seat, now + 599_999))).toBe("0:01");
    expect(formatClock(secondsLeft(seat, now + 600_000))).toBe("0:00");
  });

  it("formats the countdown", () => {
    expect(formatClock(300)).toBe("5:00");
    expect(formatClock(61)).toBe("1:01");
    expect(formatClock(-3)).toBe("0:00");
  });
});

describe("messages", () => {
  it("explains each failure", () => {
    expect(reserveError(new ApiError(409, ""), 15)).toBe("Это кресло только что заняли (Ряд 2 · Место 5). Выберите другое.");
    expect(reserveError(new ApiError(404, ""), 500)).toBe("Такого кресла нет в зале (Ряд 50 · Место 10).");
    expect(payError(new ApiError(404, ""))).toContain("сбросили");
    expect(resetError(new ApiError(403, ""))).toContain("Нет прав");
    expect(resetError(new ApiError(409, ""))).toContain("ещё раз");
  });

  it("declines «место»", () => {
    expect([1, 2, 5, 11, 21, 22, 100, 112].map(seatsWord)).toEqual(["место", "места", "мест", "мест", "место", "места", "мест", "мест"]);
  });
});
