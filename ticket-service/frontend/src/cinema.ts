import artwork from "./assets/orbit.webp";
import { serverNow } from "./api";

export const POSTER = artwork;
export const FILM = "Орбита";
export const PAYMENTS_ENABLED = (import.meta.env.VITE_PAYMENTS_ENABLED ?? "true") === "true";
export const PRICE = "100 сомони";
export const SHOW_TIME = "20:30";
export const SEATS_PER_ROW = 10;
export const rowNumber = (id: number) => Math.ceil(id / SEATS_PER_ROW);
export const placeNumber = (id: number) => (id - 1) % SEATS_PER_ROW + 1;
export const seatLabel = (id: number) => `Ряд ${rowNumber(id)} · Место ${placeNumber(id)}`;

const timeZone = "Asia/Dushanbe";
const localTime = new Intl.DateTimeFormat("ru-RU", { timeZone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const date = new Intl.DateTimeFormat("ru-RU", { timeZone, day: "numeric", month: "long" });

export function nextShow(now = serverNow()) {
  const today = localTime.format(now) < SHOW_TIME;
  return { day: today ? "Сегодня" : "Завтра", date: date.format(today ? now : now + 86_400_000) };
}
