import { beforeEach, describe, expect, it } from "vitest";
import { bookings } from "./store";

const sample = (id: string, seat: number) => ({
  id,
  seat_id: seat,
  status: "held" as const,
  expires_at: new Date(Date.now() + 300_000).toISOString(),
});

describe("saved bookings", () => {
  beforeEach(() => bookings.clear());

  it("keeps the newest first and survives a reload", () => {
    bookings.add(sample("a", 1));
    bookings.add(sample("b", 2));
    bookings.reload();
    expect(bookings.all().map((b) => b.id)).toEqual(["b", "a"]);
    expect(bookings.get("a")?.holdSeconds).toBeGreaterThanOrEqual(299);
  });

  it("updates and removes", () => {
    bookings.add(sample("a", 1));
    bookings.update("a", { status: "paid" });
    expect(bookings.get("a")?.status).toBe("paid");
    bookings.update("nope", { status: "paid" });
    bookings.remove("a");
    expect(bookings.all()).toEqual([]);
  });

  it("ignores broken storage", () => {
    localStorage.setItem("partner.bookings.v1", "{not json");
    bookings.reload();
    expect(bookings.all()).toEqual([]);
  });
});
