import { withPreferences } from "./preferences";

export const CINEMA = "https://student7.softclub.tj/";
export const PAYMENT = "https://student8.softclub.tj/";
export const paymentSite = location.origin === new URL(PAYMENT).origin;
export const cinemaSite = location.origin === new URL(CINEMA).origin;

// A local deployment serves both steps at one origin.
export function cinemaHref(hash: string) {
  return paymentSite ? CINEMA + withPreferences(hash) : hash;
}

export function paymentHref(bookingId: string, ticket: string) {
  return PAYMENT + withPreferences("#/checkout/" + encodeURIComponent(bookingId) + "?ticket=" + encodeURIComponent(ticket));
}

// Never forward the bearer token or payment code. Remove the single-use ticket
// from history before the payment page starts any requests.
export function takeHandoff() {
  const [path, query] = location.hash.split("?");
  const ticket = new URLSearchParams(query).get("ticket");
  if (!ticket) return null;
  history.replaceState(null, "", path || "#/");
  const id = path.match(/^#\/checkout\/([\da-f-]{36})$/i)?.[1];
  return id ? { id, ticket } : null;
}
