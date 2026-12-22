import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { cancelDone, cancelError, refundUntil } from "./messages";

describe("cancel", () => {
  it("knows until when a ticket can be returned", () => {
    const paid = "2027-01-01T10:00:00Z";
    const at = (iso: string) => Date.parse(iso);
    expect(refundUntil(paid, 1200, at("2027-01-01T10:19:59Z"))).toBe(at("2027-01-01T10:20:00Z"));
    expect(refundUntil(paid, 1200, at("2027-01-01T10:20:00Z"))).toBeNull();
    expect(refundUntil(null, 1200)).toBeNull();
  });
  it("says what happened to the money", () => {
    expect(cancelDone({ refund: null }, 5)).toBe("Бронь отменена (Ряд 1 · Место 5), место свободно.");
    expect(cancelDone({ refund: "refunded" }, 5)).toContain("деньги вернулись");
    expect(cancelDone({ refund: "pending" }, 5)).toContain("нескольких минут");
    expect(cancelError(new ApiError(409, "Билет можно вернуть только в течение 20 минут после оплаты"))).toContain("20 минут");
    expect(cancelError(new ApiError(0, ""))).toContain("Нет связи");
  });
});
