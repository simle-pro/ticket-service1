import type { CSSProperties } from "react";
import type { Seat } from "../api";

export type SeatMark = "mine-held" | "mine-paid";

interface Props {
  seats: Seat[];
  marks: Map<number, SeatMark>;
  pending: number | null; // seat being booked right now
  onPick: (seatId: number) => void;
}

const LABEL: Record<string, string> = {
  free: "свободно",
  held: "занято",
  sold: "продано",
  "mine-held": "ваша бронь",
  "mine-paid": "ваш билет",
};

const MAX_DRAWN = 600; // above this the map is unreadable: offer a seat number field instead

function columnsFor(n: number): number {
  if (n <= 12) return n;
  if (n <= 100) return 10;
  return Math.min(24, Math.ceil(Math.sqrt(n * 1.8)));
}

export function Hall({ seats, marks, pending, onPick }: Props) {
  if (seats.length === 0) {
    return <p className="hall-empty">В зале пока нет мест. Сбросьте зал на вкладке «Сброс зала».</p>;
  }
  if (seats.length > MAX_DRAWN) {
    return <SeatNumberForm seats={seats} pending={pending} onPick={onPick} />;
  }

  const cols = columnsFor(seats.length);
  const rows: Seat[][] = [];
  for (let i = 0; i < seats.length; i += cols) rows.push(seats.slice(i, i + cols));
  const aisle = cols >= 8 ? Math.floor(cols / 2) : -1;

  return (
    <div className="hall" style={{ "--cols": cols } as CSSProperties}>
      <svg className="screen" viewBox="0 0 400 40" preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <linearGradient id="screen-glow" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="var(--screen)" stopOpacity="0.55" />
            <stop offset="1" stopColor="var(--screen)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d="M10 8 Q200 -6 390 8 L370 40 Q200 26 30 40 Z" fill="url(#screen-glow)" />
        <path d="M10 8 Q200 -6 390 8" fill="none" stroke="var(--ink)" strokeWidth="3" strokeLinecap="round" />
      </svg>
      <p className="screen-label">Экран</p>

      <div className="rows" role="grid" aria-label="Схема зала">
        {rows.map((row, r) => (
          <div className="row" role="row" key={r}>
            {row.map((seat, c) => {
              const mark = marks.get(seat.id);
              const state = mark ?? seat.status;
              const center = (cols - 1) / 2;
              // Rows bend into an arc facing the screen; front rows bend more.
              const lift = ((c - center) / center) ** 2 * (14 - Math.min(r, 6) * 1.5);
              const disabled = state !== "free" && state !== "mine-held";
              return (
                <button
                  key={seat.id}
                  type="button"
                  role="gridcell"
                  className={`seat seat--${state}${seat.id >= 100 ? " seat--long" : ""}${c === aisle ? " seat--aisle" : ""}${pending === seat.id ? " seat--pending" : ""}`}
                  style={{ transform: `translateY(${(-lift).toFixed(1)}px)` }}
                  disabled={disabled || pending !== null}
                  aria-label={`Место ${seat.id}, ${LABEL[state]}`}
                  onClick={() => onPick(seat.id)}
                >
                  {seat.id}
                </button>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

function SeatNumberForm({ seats, pending, onPick }: Omit<Props, "marks">) {
  const free = seats.filter((s) => s.status === "free").length;
  return (
    <form
      className="seat-form"
      onSubmit={(e) => {
        e.preventDefault();
        const n = Number(new FormData(e.currentTarget).get("seat"));
        if (Number.isInteger(n) && n > 0) onPick(n);
      }}
    >
      <p>
        В зале {seats.length.toLocaleString("ru-RU")} мест, свободно {free.toLocaleString("ru-RU")}. Схема для такого
        зала не помещается на экран, поэтому введите номер места.
      </p>
      <label>
        Номер места
        <input name="seat" type="number" min={1} max={seats.length} required inputMode="numeric" />
      </label>
      <button type="submit" className="btn btn--primary" disabled={pending !== null}>
        Забронировать
      </button>
    </form>
  );
}

export function Legend() {
  return (
    <ul className="legend" aria-label="Обозначения">
      <li><span className="swatch seat--free" />Свободно</li>
      <li><span className="swatch seat--mine-held" />Ваша бронь</li>
      <li><span className="swatch seat--held" />Занято</li>
      <li><span className="swatch seat--mine-paid" />Ваш билет</li>
      <li><span className="swatch seat--sold" />Продано</li>
    </ul>
  );
}
