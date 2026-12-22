import artwork from "./assets/orbit.webp";
import pulse from "./assets/pulse.webp";
import lighthouse from "./assets/lighthouse.webp";
import spark from "./assets/spark.webp";
import { serverNow } from "./api";

export const ANDROID_APP = /ParterAndroid\//.test(navigator.userAgent);
export const POSTER = artwork;
export const FILM = "Орбита";
export const PAYMENTS_ENABLED = (import.meta.env.VITE_PAYMENTS_ENABLED ?? "true") === "true";
export const PRICE = "100 сомони";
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
    id: 1, title: FILM, poster: POSTER, genre: "Фантастика", duration: "2 ч 18 мин",
    age: "16+", time: SHOW_TIME, hall: 1,
    description: "На краю Солнечной системы астронавт ловит сигнал с Земли. Его собственный голос просит не возвращаться.",
  },
  {
    id: 2, title: "Импульс", poster: pulse, genre: "Боевик", duration: "1 ч 56 мин",
    age: "16+", time: "21:15", hall: 2,
    description: "До рассвета гонщице нужно пересечь ночной город. За ней по пятам идёт пилот, который знает все её маршруты.",
  },
  {
    id: 3, title: "Маяк", poster: lighthouse, genre: "Триллер", duration: "1 ч 48 мин",
    age: "18+", time: "22:00", hall: 3,
    description: "Во время шторма на заброшенном острове загорается маяк. Спасатель отправляется на поиски пропавшего брата.",
  },
  {
    id: 4, title: "Искра", poster: spark, genre: "Мультфильм", duration: "1 ч 32 мин",
    age: "6+", time: "18:45", hall: 4,
    description: "Лисёнок и крошечный светлячок отправляются в самую чащу леса, чтобы вернуть звёзды на ночное небо.",
  },
];

export function getFilm(id?: number | null): Film {
  return FILMS.find(film => film.id === id) ?? FILMS[0];
}

export const SEATS_PER_ROW = 10;
export const rowNumber = (id: number) => Math.ceil(id / SEATS_PER_ROW);
export const placeNumber = (id: number) => (id - 1) % SEATS_PER_ROW + 1;
export const seatLabel = (id: number) => `Ряд ${rowNumber(id)} · Место ${placeNumber(id)}`;

const timeZone = "Asia/Dushanbe";
const localTime = new Intl.DateTimeFormat("ru-RU", { timeZone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const date = new Intl.DateTimeFormat("ru-RU", { timeZone, day: "numeric", month: "long" });

export function nextShow(now = serverNow(), time = SHOW_TIME) {
  const today = localTime.format(now) < time;
  return { day: today ? "Сегодня" : "Завтра", date: date.format(today ? now : now + 86_400_000) };
}
