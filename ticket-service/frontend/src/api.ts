// Public API of ticket-service. In production the page and the API share one domain (Caddy proxy),
// so every request is same-origin and needs no CORS.

export type SeatStatus = "free" | "held" | "sold";
export type BookingStatus = "held" | "paid" | "expired" | "refunded" | "cancelled";

export interface Seat {
  id: number;
  status: SeatStatus;
}

export interface Wallet {
  balance: number;
  amount: number;
  currency: string;
  last4: string;
  is_demo: boolean;
}

export interface Receipt {
  payment_id: string;
  booking_id: string;
  amount: number;
  currency: string;
  last4: string;
  paid_at: string;
}

export interface RaceResult {
  attempts: number;
  reserved: number;
  paid: number;
  conflicts: number;
  errors: number;
  duration_ms: number;
  winner: number | null;
  seat_id: number;
  seat_sold: boolean;
  debits: number;
  first_arrival: number;
  delays_ms: number[];
}

export interface Booking {
  id: string;
  film_id?: number;
  seat_id: number;
  status: BookingStatus;
  expires_at: string;
  payment_code?: string | null;
  payment_status?: string | null;
  receipt?: Receipt | null;
  paid_at?: string | null;
  created_at?: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number, // 0 = no answer (network down, proxy unreachable)
    readonly detail: string,
  ) {
    super(`HTTP ${status}: ${detail}`);
  }
}

// Use the clock from booking responses. Other endpoints only have whole-second HTTP Date.
let clockOffsetMs = 0;
let preciseClock = false;

export function serverNow(): number {
  return Date.now() + clockOffsetMs;
}

export function updateClockOffset(dateHeader: string | null, sentAt: number, receivedAt: number, serverMs?: string | null): void {
  const stamp = Number(serverMs);
  if (Number.isSafeInteger(stamp) && stamp > 0) {
    // Keep a good estimate while it falls inside this request's round trip.
    // This avoids jumping a second when requests take different amounts of time.
    if (!preciseClock || stamp < sentAt + clockOffsetMs || stamp > receivedAt + clockOffsetMs) {
      clockOffsetMs = stamp - (sentAt + receivedAt) / 2;
    }
    preciseClock = true;
    return;
  }
  if (preciseClock || !dateHeader) return;
  const server = Date.parse(dateHeader);
  if (Number.isNaN(server)) return;
  // The header has 1 s precision: +500 ms is the middle of that second.
  clockOffsetMs = server + 500 - (sentAt + receivedAt) / 2;
}

export function resetClockOffset(): void {
  clockOffsetMs = 0;
  preciseClock = false;
}

export async function request<T>(method: string, path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  const sentAt = Date.now();
  let resp: Response;
  try {
    resp = await fetch(path, {
      method,
      headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      signal: path.startsWith("/seats") && typeof AbortSignal.timeout === "function" ? AbortSignal.timeout(6000) : undefined,
    });
  } catch {
    throw new ApiError(0, "network");
  }
  updateClockOffset(resp.headers.get("Date"), sentAt, Date.now(), resp.headers.get("X-Server-Time-Ms"));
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
  seats: (filmId = 1) => request<Seat[]>("GET", `/seats?film_id=${filmId}`),
};

// The checkout service holds a seat for 10 minutes. Only the server can set the deadline.
const CHECKOUT_HOLD_SECONDS = 600;

export function secondsLeft(b: Pick<Booking, "expires_at">, now = serverNow()): number {
  const end = Date.parse(b.expires_at);
  if (Number.isNaN(end)) return 0;
  return Math.min(CHECKOUT_HOLD_SECONDS, Math.max(0, Math.ceil((end - now) / 1000)));
}

export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}
