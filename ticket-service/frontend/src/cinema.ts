import { tr } from "./i18n";
import { locale, preferences } from "./preferences";
import artwork from "./assets/orbit.webp";
import pulse from "./assets/pulse.webp";
import lighthouse from "./assets/lighthouse.webp";
import spark from "./assets/spark.webp";
import { serverNow } from "./api";

export const ANDROID_APP = /ParterAndroid\//.test(navigator.userAgent);
export const POSTER = artwork;
export const PAYMENTS_ENABLED = (import.meta.env.VITE_PAYMENTS_ENABLED ?? "true") === "true";
export const ticketPrice = () => tr("100 сомони");
export const SHOW_TIME = "20:30";
export interface Film {
  id: number;
  title: string;
  poster: string;
  genre: string;
  duration: string;
  age: string;
  time: string;
  hall: number;
  description: string;
}

export const FILMS: Film[] = [
  {
    id: 1, get title() { return tr("Орбита"); }, poster: POSTER, get genre() { return tr("Фантастика"); }, get duration() { return tr("2 ч 18 мин"); },
    age: "16+", time: SHOW_TIME, hall: 1,
    get description() { return tr("На краю Солнечной системы астронавт ловит сигнал с Земли. Его собственный голос просит не возвращаться."); },
  },
  {
    id: 2, get title() { return tr("Импульс"); }, poster: pulse, get genre() { return tr("Боевик"); }, get duration() { return tr("1 ч 56 мин"); },
    age: "16+", time: "21:15", hall: 2,
    get description() { return tr("До рассвета гонщице нужно пересечь ночной город. За ней по пятам идёт пилот, который знает все её маршруты."); },
  },
  {
    id: 3, get title() { return tr("Маяк"); }, poster: lighthouse, get genre() { return tr("Триллер"); }, get duration() { return tr("1 ч 48 мин"); },
    age: "18+", time: "22:00", hall: 3,
    get description() { return tr("Во время шторма на заброшенном острове загорается маяк. Спасатель отправляется на поиски пропавшего брата."); },
  },
  {
    id: 4, get title() { return tr("Искра"); }, poster: spark, get genre() { return tr("Мультфильм"); }, get duration() { return tr("1 ч 32 мин"); },
    age: "6+", time: "18:45", hall: 4,
    get description() { return tr("Лисёнок и крошечный светлячок отправляются в самую чащу леса, чтобы вернуть звёзды на ночное небо."); },
  },
];

export function getFilm(id?: number | null): Film {
  return FILMS.find(film => film.id === id) ?? FILMS[0];
}

export const SEATS_PER_ROW = 10;
export const rowNumber = (id: number) => Math.ceil(id / SEATS_PER_ROW);
export const placeNumber = (id: number) => (id - 1) % SEATS_PER_ROW + 1;
export const seatLabel = (id: number) => tr("Ряд {0} · Место {1}", rowNumber(id), placeNumber(id));

const timeZone = "Asia/Dushanbe";
const localTime = new Intl.DateTimeFormat("ru-RU", { timeZone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

// Android WebView can fall back to US dates and AM/PM when Tajik ICU data is absent.
const receiptClock = new Intl.DateTimeFormat("en-GB", {
  timeZone, day: "2-digit", month: "2-digit", year: "numeric",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

export function receiptDateTime(value: string) {
  const parts = Object.fromEntries(receiptClock.formatToParts(Date.parse(value)).map(part => [part.type, part.value]));
  const date = [parts.day, parts.month, parts.year].join(preferences().lang === "en" ? "/" : ".");
  return date + ", " + [parts.hour, parts.minute, parts.second].join(":");
}

// Some browsers silently fall back to Russian when the Tajik ICU data is missing.
const tajikMonths = [
  "январ", "феврал", "март", "апрел", "май", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр",
];
const calendar = new Intl.DateTimeFormat("en-GB", { timeZone, day: "numeric", month: "numeric", year: "numeric" });
const dates = new Map<string, Intl.DateTimeFormat>();

export function cinemaDate(value: number | string, withYear = false) {
  const time = typeof value === "number" ? value : Date.parse(value);
  if (preferences().lang === "tg") {
    const parts = calendar.formatToParts(time);
    const part = (name: string) => Number(parts.find(item => item.type === name)?.value);
    return part("day") + " " + tajikMonths[part("month") - 1] + (withYear ? " " + part("year") : "");
  }
  const key = locale() + withYear;
  if (!dates.has(key)) {
    dates.set(key, new Intl.DateTimeFormat(locale(), {
      timeZone, day: "numeric", month: "long", year: withYear ? "numeric" : undefined,
    }));
  }
  return dates.get(key)!.format(time);
}

export function cinemaTime(value: number | string) {
  return localTime.format(typeof value === "number" ? value : Date.parse(value));
}

export function nextShow(now = serverNow(), time = SHOW_TIME) {
  const today = cinemaTime(now) < time;
  return { day: today ? tr("Сегодня") : tr("Завтра"), date: cinemaDate(today ? now : now + 86_400_000) };
}
