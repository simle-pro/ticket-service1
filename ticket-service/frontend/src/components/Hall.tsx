import { tr } from "../i18n";
import { useEffect, useRef, useState } from "react";
import { Eye } from "lucide-react";
import { ANDROID_APP, ticketPrice, type Film } from "../cinema";
import type { Booking, Seat } from "../api";
import { cinemaSite } from "../sites";
import { Reservation } from "./Reservation";
import { Legend, SeatMap, type SeatMark } from "./SeatMap";
import { SeatPreview } from "./SeatPreview";
import { Showtime } from "./Showtime";

export type { SeatMark } from "./SeatMap";

interface Props {
  film: Film;
  seats: Seat[] | null;
  marks: Map<number, SeatMark>;
  pending: number | null;
  hold: Booking | null;
  focusSeat?: number;
  restoring?: boolean;
  onSelect: (id: number | null) => void;
  onContinue: () => void;
  offline: boolean;
}

export function Hall({ film, seats, marks, pending, hold, focusSeat, restoring, onSelect, onContinue, offline }: Props) {
  const [preview, setPreview] = useState(false);
  const resume = useRef(!!focusSeat || !!restoring || !!hold);
  const locked = pending !== null || !!restoring || offline;
  const selected = hold?.seat_id ?? null;
  const available = seats?.filter(seat => seat.status === "free").length;
  const canPreview = seats && seats.length > 0 && seats.length <= 150;
  const openView = canPreview ? () => setPreview(true) : null;

  useEffect(() => {
    if (!resume.current || !seats) return;
    resume.current = false;
    document.getElementById("choose-seat")?.scrollIntoView?.();
  }, [seats]);

  return (
    <>
      <Showtime film={film} openPreview={openView} />
      <section className="cinema-width choose-seat" id="choose-seat" aria-labelledby="seat-heading">
        <div className="plan">
          <div className="plan-head">
            <div className="map-title">
              <h2 id="seat-heading">{tr("Выбор места")}</h2>
              {selected && openView
                ? <button className="seat-view" type="button" onClick={openView}><Eye size={17} />{tr("Вид с места")}</button>
                : <span>{ticketPrice()}</span>}
            </div>
            <Legend owned={marks.size > 0} />
          </div>
          <p className="hold-hint">{hold ? tr("При смене места время брони сохранится.") : tr("Нажмите на свободное кресло, чтобы занять его на 10 минут.")}</p>
          {offline && <p className="map-alert" role="alert">{ANDROID_APP && !cinemaSite ? tr("Нет связи с залом. Подключите телефон к той же сети Wi-Fi, что и Mac. Пробуем снова…") : tr("Потеряна связь с залом. Обновляем данные…")}</p>}
          {available === 0 && !!seats?.length && <p className="map-alert" role="status">{tr("Свободных мест на этот сеанс нет.")}</p>}
          {seats ? <SeatMap seats={seats} marks={marks} selected={pending || selected} locked={locked} choose={onSelect} />
            : !offline && <p className="map-message" role="status">{tr("Загружаем схему зала…")}</p>}
          {!!seats?.length && <p className="map-total">{tr("Свободно {0} из {1}", available, seats.length)}</p>}
        </div>
        <Reservation film={film} openView={openView} hold={hold} pending={pending}
          offline={offline} clear={() => onSelect(null)} reserve={onContinue} />
      </section>
      {preview && canPreview && <SeatPreview hall={film.hall} poster={film.poster}
        seats={seats.map(s => s.id === selected ? { ...s, status: "free" } : s)}
        selected={selected} hold={hold} locked={locked}
        onClose={() => setPreview(false)} onSelect={onSelect} />}
    </>
  );
}
