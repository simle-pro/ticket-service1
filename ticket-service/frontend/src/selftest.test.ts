import { describe, expect, it } from "vitest";
import { reportText, runSelfTest } from "./selftest";

// A tiny in-memory backend that behaves like ticket-service.
function fakeBackend(token: string, opts: { brokenRace?: boolean; demo?: boolean } = {}) {
  let seats = new Map<number, string>();
  const bookings = new Map<string, { seat: number; status: string }>();
  let n = 0;
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
  const impl = async (path: RequestInfo | URL, init?: RequestInit) => {
    const url = String(path);
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const auth = (init?.headers as Record<string, string>)?.Authorization;
    if (url === "/test/reset") return json(401, { detail: "Invalid team token" });
    if (url === "/api/admin/overview") return json(401, { detail: "Войдите" });
    if (url === "/api/admin/reset") {
      if (auth !== `Bearer ${token}`) return json(403, { detail: "Нужны права администратора" });
      seats = new Map(Array.from({ length: body.seats }, (_, i) => [i + 1, "free"]));
      bookings.clear();
      return json(200, { status: "ok" });
    }
    if (url === "/api/race" && opts.demo && auth === `Bearer ${token}`) {
      return json(200, { attempts: 300, reserved: 1, paid: 1, conflicts: 299, errors: 0 });
    }
    if (url === "/seats") return json(200, [...seats].map(([id, status]) => ({ id, status })));
    if (url === "/bookings" && method === "POST") {
      if (!seats.has(body.seat_id)) return json(404, { detail: "Seat not found" });
      if (seats.get(body.seat_id) !== "free" && !opts.brokenRace) return json(409, { detail: "busy" });
      seats.set(body.seat_id, "held");
      const id = `b${++n}`;
      bookings.set(id, { seat: body.seat_id, status: "held" });
      return json(201, { id, seat_id: body.seat_id, status: "held", expires_at: "" });
    }
    const pay = url.match(/^\/bookings\/(.+)\/pay$/);
    if (pay) {
      if (opts.demo) return json(401, {});
      const b = bookings.get(pay[1]);
      if (!b) return json(404, { detail: "booking not found" });
      return b.status === "held" ? json(202, {}) : json(409, { detail: "not held" });
    }
    const get = url.match(/^\/bookings\/(.+)$/);
    if (get) {
      const b = bookings.get(get[1]);
      return b ? json(200, { id: get[1], seat_id: b.seat, status: b.status }) : json(404, { detail: "booking not found" });
    }
    if (url === "/webhooks/payment") return json(401, { result: "invalid token" });
    return json(404, { detail: "Not Found" });
  };
  const expireSeat2 = () => {
    for (const b of bookings.values()) if (b.seat === 2) { b.status = "expired"; seats.set(2, "free"); }
  };
  return { impl: impl as typeof fetch, expireSeat2 };
}

describe("self-test", () => {
  it("passes against a correct backend and never puts the token into the report", async () => {
    const be = fakeBackend("secret-token");
    const res = await runSelfTest(
      { authToken: "secret-token", restoreSeats: 100, restoreHold: 300, crowd: 10, fetchImpl: be.impl, sleep: async () => be.expireSeat2() },
      () => {},
    );
    expect(res.filter((r) => r.verdict === "fail")).toEqual([]);
    expect(res.at(-1)?.title).toContain("Вернуть зал: 100 мест");
    const text = reportText(res, new Date(), 1234);
    expect(text).toContain("0 не прошли");
    expect(text).not.toContain("secret-token");
  });

  it("checks the protected payment route and the isolated race in demo mode", async () => {
    const be = fakeBackend("guest-test-admin", { demo: true });
    const res = await runSelfTest({
      authToken: "guest-test-admin", restoreSeats: 100, restoreHold: 300, crowd: 10, demo: true,
      fetchImpl: be.impl, sleep: async () => be.expireSeat2(),
    }, () => {});
    expect(res.filter(r => r.verdict === "fail")).toEqual([]);
    expect(res.some(r => r.got === "300 / 1 / 1 / 299 / 0")).toBe(true);
    expect(res.filter(r => r.exchanges.some(e => e.path.endsWith("/pay"))).map(r => r.got)).toEqual(["401"]);
  });

  it("stops at once without admin rights", async () => {
    const be = fakeBackend("secret-token");
    const res = await runSelfTest({ authToken: "wrong", restoreSeats: 100, restoreHold: 300, fetchImpl: be.impl, sleep: async () => {} }, () => {});
    expect(res.map((r) => r.verdict)).toEqual(["pass", "pass", "fail", "fail"]);
    expect(res[3].got).toContain("нет прав администратора");
  });

  it("catches a double booking", async () => {
    const be = fakeBackend("t", { brokenRace: true });
    const res = await runSelfTest({ authToken: "t", restoreSeats: 10, restoreHold: 5, crowd: 5, fetchImpl: be.impl, sleep: async () => be.expireSeat2() }, () => {});
    const race = res.find((r) => r.title.includes("одновременно бронируют"))!;
    expect(race.verdict).toBe("fail");
    expect(race.got).toContain("5× 201");
  });
});
