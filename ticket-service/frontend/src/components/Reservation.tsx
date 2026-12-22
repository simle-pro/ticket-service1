import { Armchair, Eye, Ticket, X } from "lucide-react";
import { PRICE, nextShow, seatLabel, type Film } from "../cinema";

interface Props {
  film: Film;
  selected: number | null;
  pending: boolean;
  offline: boolean;
  loggedIn: boolean;
  openView: (() => void) | null;
  clear: () => void;
  reserve: () => void;
}

export function Reservation({ film, selected, pending, loggedIn, offline, openView, clear, reserve }: Props) {
  const show = nextShow(undefined, film.time);
  const action = pending ? "Бронируем…" : selected && !loggedIn ? "Войти и забронировать" : "Забронировать";
  const disabled = !selected || pending || offline;
  return (
    <aside className="reservation" aria-label="Ваш билет">
      <div className="stub-top">
        <div className="stub-title"><h2>Ваш билет</h2><i aria-hidden="true" /></div>
        <div className="stub-film">
          <img src={film.poster} alt="" />
          <div>
            <strong>{film.title}</strong>
            <p>{show.day}, {show.date} · {film.time}</p>
            <p>Зал {film.hall} · 2D · На русском</p>
          </div>
        </div>
      </div>
      <div className="perforation" aria-hidden="true" />
      <div className="stub-bottom">
        <div className="stub-seat" aria-live="polite">
          <Armchair size={21} />
          {selected ? <strong key={selected}>{seatLabel(selected)}</strong> : <span>Выберите место на схеме</span>}
          {selected && <button type="button" disabled={pending} aria-label="Убрать место" onClick={clear}><X size={18} /></button>}
        </div>
        {selected && openView && <button type="button" className="seat-view" onClick={openView}><Eye size={17} />Вид с места</button>}
        <div className="stub-amount"><span>{selected ? "Итого" : "Цена билета"}</span><strong>{PRICE}</strong></div>
        <button type="button" className="action-hot" disabled={disabled} onClick={reserve}><Ticket size={20} />{action}</button>
      </div>
      {selected && <div className="mobile-reserve">
        <div><strong>{seatLabel(selected)}</strong><span>{PRICE}</span></div>
        <button type="button" className="action-hot" disabled={disabled} onClick={reserve}>{pending ? "Бронируем…" : loggedIn ? "Забронировать" : "Войти и продолжить"}</button>
      </div>}
    </aside>
  );
}
