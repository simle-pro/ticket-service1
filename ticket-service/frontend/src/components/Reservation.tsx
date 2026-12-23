import { tr } from "../i18n";
import { Armchair, Clock3, Eye, Ticket, X } from "lucide-react";
import { ticketPrice, nextShow, seatLabel, type Film } from "../cinema";

import { formatClock, type Booking } from "../api";
import { useSecondsLeft } from "../hooks";

export function HoldClock({ hold }: { hold: Booking }) {
  const left = useSecondsLeft(hold);
  return <span className="seat-clock" role="timer" aria-label={tr("До конца брони")}><Clock3 size={16} />{formatClock(left)}</span>;
}

interface Props {
  film: Film;
  hold: Booking | null;
  pending: number | null;
  offline: boolean;
  openView: (() => void) | null;
  clear: () => void;
  reserve: () => void;
}

export function Reservation({ film, hold, pending, offline, openView, clear, reserve }: Props) {
  const selected = pending || hold?.seat_id || null;
  const show = nextShow(hold?.created_at ? Date.parse(hold.created_at) : undefined, film.time);
  const action = pending === 0 ? tr("Освобождаем…") : pending ? tr("Бронируем…") : hold ? tr("Получить код") : tr("Выберите место");
  const disabled = !hold || pending !== null || offline;
  return (
    <aside className="reservation" aria-label={tr("Ваш билет")}>
      <div className="stub-top">
        <div className="stub-title"><h2>{tr("Ваш билет")}</h2><i aria-hidden="true" /></div>
        <div className="stub-film">
          <img src={film.poster} alt="" />
          <div>
            <strong>{film.title}</strong>
            <p>{show.day}, {show.date} · {film.time}</p>
            <p>{tr("Зал {0} · 2D · На русском", film.hall)}</p>
          </div>
        </div>
      </div>
      <div className="perforation" aria-hidden="true" />
      <div className="stub-bottom">
        <div className="stub-seat" aria-live="polite">
          <Armchair size={21} />
          {selected ? <strong key={selected}>{seatLabel(selected)}</strong> : <span>{tr("Выберите место на схеме")}</span>}
          {hold && <button type="button" disabled={disabled} aria-label={tr("Освободить место")} onClick={clear}><X size={18} /></button>}
        </div>
        {hold && <div className="stub-deadline">{tr("До конца брони")} <HoldClock hold={hold} /></div>}
        {selected && openView && <button type="button" className="seat-view" onClick={openView}><Eye size={17} />{tr("Вид с места")}</button>}
        <div className="stub-amount"><span>{selected ? tr("Итого") : tr("Цена билета")}</span><strong>{ticketPrice()}</strong></div>
        <button type="button" className="action-hot" disabled={disabled} onClick={reserve}><Ticket size={20} />{action}</button>
      </div>
      {selected && <div className="mobile-reserve">
        {hold && <button type="button" className="mobile-release" disabled={disabled} aria-label={tr("Освободить место")} onClick={clear}><X size={17} /></button>}
        <div><strong>{seatLabel(selected)}</strong><span>{ticketPrice()} {hold && <HoldClock hold={hold} />}</span></div>
        <button type="button" className="action-hot" disabled={disabled} onClick={reserve}>{action}</button>
      </div>}
    </aside>
  );
}
