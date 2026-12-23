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
  seats: (filmId = 1) => request<Seat[]>("GET", `/seats?film_id=${filmId}`),
};

export function secondsLeft(b: Pick<Booking, "expires_at">, now = serverNow()): number {
  const end = Date.parse(b.expires_at);
  if (Number.isNaN(end)) return 0;
  // rounding (not ceil): the clock estimate is ±0.5 s, so a fresh 300 s hold shows 5:00, not 5:01
  return Math.max(0, Math.round((end - now) / 1000));
}

export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}
