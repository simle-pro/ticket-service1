// Public API of ticket-service. In production the page and the API share one domain (Caddy proxy),
// so every request is same-origin and needs no CORS.

export type SeatStatus = "free" | "held" | "sold";
export type BookingStatus = "held" | "paid" | "expired" | "refunded";

export interface Seat {
  id: number;
  status: SeatStatus;
}

export interface Booking {
  id: string;
  seat_id: number;
  status: BookingStatus;
  expires_at: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number, // 0 = no answer (network down, proxy unreachable)
    readonly detail: string,
  ) {
    super(`HTTP ${status}: ${detail}`);
  }
}

// Difference between the server clock and this device, so the countdown follows the server
// even when the phone's clock is wrong. Taken from the Date header of every answer.
let clockOffsetMs = 0;

export function serverNow(): number {
  return Date.now() + clockOffsetMs;
}

export function updateClockOffset(dateHeader: string | null, sentAt: number, receivedAt: number): void {
  if (!dateHeader) return;
  const server = Date.parse(dateHeader);
  if (Number.isNaN(server)) return;
  // The header has 1 s precision: +500 ms is the middle of that second.
  clockOffsetMs = server + 500 - (sentAt + receivedAt) / 2;
}

export function resetClockOffset(): void {
  clockOffsetMs = 0;
}

async function request<T>(method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  const sentAt = Date.now();
  let resp: Response;
  try {
    resp = await fetch(path, {
      method,
      headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network");
  }
  updateClockOffset(resp.headers.get("Date"), sentAt, Date.now());
  const text = await resp.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!resp.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data ? String((data as { detail: unknown }).detail) : text.slice(0, 200);
    throw new ApiError(resp.status, detail);
  }
  return data as T;
}

export const api = {
  seats: () => request<Seat[]>("GET", "/seats"),
  reserve: (seatId: number) => request<Booking>("POST", "/bookings", { seat_id: seatId }),
  booking: (id: string) => request<Booking>("GET", `/bookings/${encodeURIComponent(id)}`),
  pay: (id: string) => request<Booking>("POST", `/bookings/${encodeURIComponent(id)}/pay`),
  reset: (token: string, seats: number, holdSeconds: number) =>
    request<{ status: string }>("POST", "/test/reset", { seats, hold_seconds: holdSeconds }, { "X-Team-Token": token }),
};

export function secondsLeft(b: Pick<Booking, "expires_at">, now = serverNow()): number {
  const end = Date.parse(b.expires_at);
  if (Number.isNaN(end)) return 0;
  return Math.max(0, Math.ceil((end - now) / 1000));
}

export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}
