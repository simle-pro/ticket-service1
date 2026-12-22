import { useSyncExternalStore } from "react";
import { serverNow, type Booking } from "./api";

// Bookings made in this browser. The backend has no "my bookings" endpoint and no accounts,
// so the list lives in localStorage; statuses are refreshed from GET /bookings/{id}.

export interface SavedBooking extends Booking {
  createdAt: number;
  paymentStartedAt?: number;
  holdSeconds: number; // length of the hold when it was made, for the countdown ring
  missing?: boolean; // GET answered 404: the hall was reset
}

const KEY = "partner.bookings.v1";
const listeners = new Set<() => void>();
let cache: SavedBooking[] = load();

function load(): SavedBooking[] {
  try {
    const raw = localStorage.getItem(KEY);
    const data: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(data) ? (data as SavedBooking[]).filter((b) => b && typeof b.id === "string") : [];
  } catch {
    return [];
  }
}

function save(next: SavedBooking[]): void {
  cache = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    // private mode or full storage: keep working from memory
  }
  listeners.forEach((l) => l());
}

export const bookings = {
  all: (): SavedBooking[] => cache,
  get: (id: string | null): SavedBooking | undefined => cache.find((b) => b.id === id),
  add(b: Booking): SavedBooking {
    const holdSeconds = Math.max(1, Math.round((Date.parse(b.expires_at) - serverNow()) / 1000));
    const saved: SavedBooking = { ...b, createdAt: Date.now(), holdSeconds };
    save([saved, ...cache.filter((x) => x.id !== b.id)]);
    return saved;
  },
  update(id: string, patch: Partial<SavedBooking>): void {
    if (!cache.some((b) => b.id === id)) return;
    save(cache.map((b) => (b.id === id ? { ...b, ...patch } : b)));
  },
  remove(id: string): void {
    save(cache.filter((b) => b.id !== id));
  },
  clear(): void {
    save([]);
  },
  subscribe(l: () => void): () => void {
    listeners.add(l);
    return () => listeners.delete(l);
  },
  reload(): void {
    cache = load();
    listeners.forEach((l) => l());
  },
};

// Another tab changed the list.
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => e.key === KEY && bookings.reload());
}

export function useBookings(): SavedBooking[] {
  return useSyncExternalStore(bookings.subscribe, bookings.all, bookings.all);
}

export const isFinal = (b: Pick<Booking, "status">) => b.status !== "held";
