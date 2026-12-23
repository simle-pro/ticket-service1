import { tr } from "../i18n";
import { Check, X } from "lucide-react";
import { useState, type CSSProperties } from "react";
import type { Seat } from "../api";
import { placeNumber, rowNumber, seatLabel, SEATS_PER_ROW } from "../cinema";

export type SeatMark = "mine-held" | "mine-paid";
export type SeatMapProps = {
  seats: Seat[];
  selected: number | null;
  marks: Map<number, SeatMark>;
  locked: boolean;
  choose: (id: number) => void;
};

const labels = {
  get free() { return tr("Свободно"); },
  get held() { return tr("Занято"); },
  get sold() { return tr("Продано"); },
  get "mine-held"() { return tr("Ваша бронь"); },
  get "mine-paid"() { return tr("Ваш билет"); },
};

export function SeatMap({ seats, marks, selected, locked, choose }: SeatMapProps) {
  if (!seats.length) return <p className="map-message">{tr("В этом зале пока нет мест.")}</p>;
  if (seats.length > 600) return <SeatSearch seats={seats} locked={locked} choose={choose} />;

  const rows: Seat[][] = [];
  for (const seat of seats) (rows[rowNumber(seat.id) - 1] ??= []).push(seat);
  return (
    <div className="seat-map">
      <div className="projection" aria-hidden="true">
        <svg viewBox="0 0 680 62" preserveAspectRatio="none">
          <defs>
            <linearGradient id="projection-light" x1="0" x2="0" y1="0" y2="1">
              <stop stopColor="#c9ddff" stopOpacity=".21" /><stop offset="1" stopColor="#a7c2f2" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="projection-rim">
              <stop stopColor="#828d9c" /><stop offset=".5" stopColor="#fafbff" /><stop offset="1" stopColor="#828d9c" />
            </linearGradient>
          </defs>
          <path d="M14 22 Q340 -14 666 22 L680 62 H0Z" fill="url(#projection-light)" />
          <path d="M14 22 Q340 -14 666 22" stroke="url(#projection-rim)" strokeWidth="3" strokeLinecap="round" fill="none" />
        </svg>
        <span>{tr("Экран")}</span>
      </div>
      <div className="chair-grid" role="group" aria-label={tr("Схема зала")}>
        {rows.map((row, i) => (
          <div className="chair-row" key={i} role="group" aria-label={tr("Ряд {0}", i + 1)}>
            <span aria-hidden="true">{i + 1}</span>
            {row.map(seat => {
              const mark = marks.get(seat.id);
              const state = mark ?? seat.status;
              const active = seat.id === selected;
              const number = placeNumber(seat.id);
              const column = number + 1 + Number(number > SEATS_PER_ROW / 2);
              return (
                <button type="button" key={seat.id} className={`chair chair-${state}`}
                  style={{ gridColumn: column, "--lift": `${-(Math.abs(number - 5.5) ** 2) * .31}px` } as CSSProperties}
                  disabled={locked || (!mark && state !== "free")} aria-label={`${seatLabel(seat.id)}, ${labels[state]}`}
                  aria-pressed={active} onClick={() => choose(seat.id)}>
                  <span className="cushion" aria-hidden="true">
                    {active || mark ? <Check /> : <span>{number}</span>}
                  </span>
                  <span className="chair-tip" aria-hidden="true">{seatLabel(seat.id)}</span>
                </button>
              );
            })}
            <span aria-hidden="true">{i + 1}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function Legend({ owned }: { owned: boolean }) {
  return (
    <div className="map-key" aria-label={tr("Обозначения")}>
      <span><i />{tr("Свободно")}</span>
      <span><i className="key-selected" />{tr("Выбрано")}</span>
      <span><i className="key-busy"><X size={11} /></i>{tr("Занято")}</span>
      {owned && <span><i className="key-mine" />{tr("Ваше")}</span>}
    </div>
  );
}

function SeatSearch({ seats, locked, choose }: Pick<SeatMapProps, "seats" | "locked" | "choose">) {
  const [error, setError] = useState(false);
  return (
    <form className="seat-search" onSubmit={event => {
      event.preventDefault();
      const id = Number(new FormData(event.currentTarget).get("seat"));
      const available = seats.some(seat => seat.id === id && seat.status === "free");
      setError(!available);
      if (available) choose(id);
    }}>
      <label>{tr("Номер кресла от 1 до {0}", seats.length)}
        <input name="seat" type="number" min={1} max={seats.length} required inputMode="numeric" />
      </label>
      <button className="action-glass" disabled={locked}>{tr("Выбрать")}</button>
      {error && <p role="alert">{tr("Это кресло недоступно. Выберите другое.")}</p>}
    </form>
  );
}
