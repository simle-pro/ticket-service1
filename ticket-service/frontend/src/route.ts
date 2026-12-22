import { useEffect, useState } from "react";

export interface Route {
  page: "hall" | "login" | "register" | "checkout" | "my" | "profile" | "admin";
  param: string | null; // booking id for checkout, admin tab
  next: string | null; // where to go after signing in
}

export function parseRoute(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const parts = path.split("/").filter(Boolean);
  const next = new URLSearchParams(query).get("next");
  const page = parts[0] ?? "";
  switch (page) {
    case "login":
    case "register":
    case "my":
    case "profile":
      return { page, param: null, next };
    case "checkout":
      return { page, param: parts[1] ?? null, next: null };
    case "admin":
      return { page, param: parts[1] ?? null, next: null };
    default:
      return { page: "hall", param: null, next: null };
  }
}

export function go(hash: string): void {
  if (window.location.hash !== hash) window.location.hash = hash;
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
      return (JSON.parse(localStorage.getItem(PAYING) ?? "{}") as Record<string, number>)[id];
    } catch {
      return undefined;
    }
  },
  mark(id: string): void {
    try {
      const all = JSON.parse(localStorage.getItem(PAYING) ?? "{}") as Record<string, number>;
      if (all[id] === undefined) all[id] = Date.now();
      // keep only the last day
      for (const [k, t] of Object.entries(all)) if (Date.now() - t > 86_400_000) delete all[k];
      localStorage.setItem(PAYING, JSON.stringify(all));
    } catch {
      // ignore
    }
  },
};
