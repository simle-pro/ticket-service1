import { tr } from "./i18n";
import { useSyncExternalStore } from "react";
import { ApiError, request, type Booking, type Wallet, type RaceResult } from "./api";
import { paymentSite } from "./sites";

export type Role = "buyer" | "admin";

export interface User {
  id: string;
  username: string;
  role: Role;
  guest?: boolean;
  blocked: boolean;
  created_at: string | null;
}

interface Session {
  token: string;
  user: User;
  bookingId?: string;
}

const KEY = paymentSite ? "parter.payment.v1" : "partner.session.v1";
const GUEST_KEY = "parter.guest.v1";
const storage = () => paymentSite ? sessionStorage : localStorage;
let creatingGuest: Promise<void> | undefined;
const listeners = new Set<() => void>();
let session: Session | null = load();
let lastReason: string | null = null;

function load(key = KEY): Session | null {
  try {
    const raw = storage().getItem(key);
    const s = raw ? (JSON.parse(raw) as Session) : null;
    return s && typeof s.token === "string" && s.user ? s : null;
  } catch {
    return null;
  }
}

function set(next: Session | null, reason: string | null = null): void {
  const previous = session;
  session = next;
  lastReason = reason;
  try {
    if (next) {
      storage().setItem(KEY, JSON.stringify(next));
      // Return to the same guest wallet after signing out of an optional account.
      if (!paymentSite && next.user.guest) localStorage.setItem(GUEST_KEY, JSON.stringify(next));
    } else {
      storage().removeItem(KEY);
      if (!paymentSite && previous?.user.guest) localStorage.removeItem(GUEST_KEY);
    }
  } catch {
    // storage unavailable: the session lives until the tab is closed
  }
  listeners.forEach((l) => l());
}

async function beginGuest() {
  if (session) return;
  const guest = load() ?? load(GUEST_KEY) ?? await request<Session>("POST", "/api/auth/guest");
  if (!session) set(guest);
}

export const auth = {
  async guest() {
    if (session || paymentSite) return;
    // StrictMode, repeated clicks and concurrent tabs must not create competing cards.
    creatingGuest ??= (navigator.locks ? navigator.locks.request(KEY, beginGuest) : beginGuest())
      .finally(() => { creatingGuest = undefined; });
    return creatingGuest;
  },
  async exchange(ticket: string, bookingId: string) {
    if (!paymentSite) return;
    set(null);
    const s = await request<Session>("POST", "/api/auth/exchange", { ticket });
    if (s.bookingId !== bookingId) throw new ApiError(403, tr("Ссылка не соответствует брони"));
    set(s);
  },
  get: () => session,
  subscribe(l: () => void) {
    listeners.add(l);
    return () => listeners.delete(l);
  },
  /** Why the user was signed out (blocked, expired), shown once on the login page. */
  takeReason(): string | null {
    const r = lastReason;
    lastReason = null;
    return r;
  },
  async login(username: string, password: string) {
    set(await request<Session>("POST", "/api/auth/login", { username, password }));
  },
  async register(username: string, password: string) {
    set(await request<Session>("POST", "/api/auth/register", { username, password }));
  },
  logout(reason: string | null = null) {
    set(null, reason);
  },
  /** Re-read the user: a role change or a block by an admin applies without signing in again. */
  async refresh() {
    const token = session?.token;
    if (!token) return;
    try {
      const user = await authed<User>("GET", "/api/auth/me");
      if (session?.token === token) set({ ...session, user });
    } catch {
      // authed() already signs out on 401/403; network errors keep the session
    }
  },
};

if (typeof window !== "undefined" && !paymentSite) {
  window.addEventListener("storage", (e) => {
    if (e.key === KEY) {
      session = load();
      listeners.forEach((l) => l());
    }
  });
}

export function useSession(): Session | null {
  return useSyncExternalStore(auth.subscribe, auth.get, auth.get);
}

/** A request with the login token. 401 or 403 from auth-service ends the session. */
export async function authed<T>(method: string, path: string, body?: unknown): Promise<T> {
  const s = session;
  if (!s) throw new ApiError(401, tr("Войдите в аккаунт"));
  try {
    return await request<T>(method, path, body, { Authorization: `Bearer ${s.token}` });
  } catch (err) {
    if (s.token === session?.token && err instanceof ApiError && (err.status === 401 || (err.status === 403 && err.detail.includes("заблокирован")))) {
      set(null, err.status === 403 ? tr("Аккаунт заблокирован администратором.") : tr("Сессия закончилась, войдите снова."));
    }
    throw err;
  }
}

export interface MyBooking extends Booking {
  created_at: string;
  paid_at: string | null;
  cancelled_at: string | null;
  refunded_payment: boolean; // was paid before the cancel: the money is (being) returned
}

export interface MyBookings {
  bookings: MyBooking[];
  cancel_window_seconds: number;
}

export interface CancelResult {
  status: string;
  refund: "refunded" | "refunding" | "pending" | "manual" | null;
}

// cancels made in this tab: the page already told the user, no second toast
export const ownCancels = new Set<string>();

export const me = {
  bookings: () => authed<MyBookings>("GET", "/api/me/bookings"),
  cancel: (id: string) => {
    ownCancels.add(id);
    return authed<CancelResult>("POST", `/api/bookings/${encodeURIComponent(id)}/cancel`);
  },
  changePassword: (oldPassword: string, newPassword: string) =>
    authed<{ status: string }>("POST", "/api/auth/password", { old_password: oldPassword, new_password: newPassword }),
  reserve: (seatId: number, filmId = 1, replaceId?: string) =>
    authed<Booking>("POST", "/api/bookings", { seat_id: seatId, film_id: filmId, replace_id: replaceId }),
  release: (id: string) => authed<Booking>("POST", `/api/bookings/${encodeURIComponent(id)}/release`),
  booking: (id: string) => authed<Booking>("GET", `/api/bookings/${encodeURIComponent(id)}`),
  handoff: (id: string) => authed<{ ticket: string }>("POST", `/api/bookings/${encodeURIComponent(id)}/handoff`),
  pay: (id: string, code: string) => authed<Booking>("POST", `/api/bookings/${encodeURIComponent(id)}/pay`, { code }),
  wallet: () => authed<Wallet>("GET", "/api/wallet"),
  topUp: (amount: number, request_id: string) => authed<Wallet>("POST", "/api/wallet/top-up", { amount, request_id }),
  race: () => authed<RaceResult>("POST", "/api/race"),
};

export interface AdminBooking extends Booking {
  created_at: string;
  paid_payment_id: string | null;
  paid_at: string | null;
  valid_until: string | null;
  refund_payment_id: string | null;
  cancelled_at: string | null;
  username: string | null;
}

export interface AdminPayment {
  id: string;
  film_id?: number | null;
  booking_id: string;
  external_payment_id: string | null;
  status: string;
  counted: boolean;
  needs_refund: boolean;
  booking_marked_refunded: boolean;
  created_at: string;
  updated_at: string;
  username: string | null;
  seat_id: number | null;
}

export interface AdminUser extends User {
  bookings: number;
}

export interface Overview {
  seats: { total: number; free: number; held: number; sold: number };
  users: { total: number; admins: number };
}

export const admin = {
  overview: (filmId = 1) => authed<Overview>("GET", `/api/admin/overview?film_id=${filmId}`),
  bookings: () => authed<{ bookings: AdminBooking[] }>("GET", "/api/admin/bookings?limit=500").then((r) => r.bookings),
  payments: () => authed<{ payments: AdminPayment[] }>("GET", "/api/admin/payments?limit=500").then((r) => r.payments),
  users: () => authed<{ users: AdminUser[] }>("GET", "/api/admin/users").then((r) => r.users),
  patchUser: (id: string, patch: { role?: Role; blocked?: boolean }) => authed<User>("PATCH", `/api/admin/users/${id}`, patch),
  reset: (seats: number, holdSeconds: number) => authed<{ status: string }>("POST", "/api/admin/reset", { seats, hold_seconds: holdSeconds }),
};
