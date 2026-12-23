import { useEffect, useState } from "react";
import { FILMS } from "./cinema";

export interface Route {
  page: "catalog" | "hall" | "login" | "register" | "checkout" | "pay" | "race" | "my" | "profile" | "admin";
  param: string | null;
  next: string | null;
  seat?: number;
}

export function parseRoute(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const parts = path.split("/").filter(Boolean);
  const params = new URLSearchParams(query);
  const next = params.get("next");
  const page = parts[0] ?? "";
  switch (page) {
    case "film": {
      const film = FILMS.find(item => String(item.id) === parts[1]);
      if (!film || parts.length !== 2) return { page: "catalog", param: null, next: null };
      const seat = Number(params.get("seat"));
      return {
        page: "hall", param: String(film.id), next: null,
        ...(Number.isSafeInteger(seat) && seat > 0 ? { seat } : {}),
      };
    }
    case "login":
    case "register":
    case "race":
    case "my":
    case "profile":
      return { page, param: null, next };
    case "pay":
    case "checkout":
      return { page, param: parts[1] ?? null, next: null };
    case "admin":
      return { page, param: parts[1] ?? null, next: null };
    default:
      return { page: "catalog", param: null, next: null };
  }
}

export function go(hash: string): void {
  if (window.location.hash !== hash) window.location.hash = hash;
}

export function filmHref(filmId: number, seat?: number | null): string {
  return `#/film/${filmId}${seat ? `?seat=${seat}` : ""}`;
}

export function loginHref(next: string): string {
  return `#/login?next=${encodeURIComponent(next)}`;
}

export function useRoute(): Route {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const on = () => {
      setHash(window.location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return parseRoute(hash);
}

// Pressing "Оплатить" is remembered per booking, so after a reload the page still says
// "waiting for confirmation" instead of offering to pay again.
const PAYING = "partner.paying.v1";

export const paying = {
  get(id: string): number | undefined {
    try {
      return (JSON.parse(sessionStorage.getItem(PAYING) ?? "{}") as Record<string, number>)[id];
    } catch {
      return undefined;
    }
  },
  mark(id: string): void {
    try {
      const all = JSON.parse(sessionStorage.getItem(PAYING) ?? "{}") as Record<string, number>;
      if (all[id] === undefined) all[id] = Date.now();
      // keep only the last day
      for (const [k, t] of Object.entries(all)) if (Date.now() - t > 86_400_000) delete all[k];
      sessionStorage.setItem(PAYING, JSON.stringify(all));
    } catch {
      // ignore
    }
  },
};
