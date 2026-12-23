import { tr } from "../i18n";
import { ArrowUpRight, Clock3, History, Ticket } from "lucide-react";
import { cinemaTime, getFilm, PAYMENTS_ENABLED, ticketPrice, seatLabel } from "../cinema";
import { formatClock, secondsLeft } from "../api";
import type { MyBooking } from "../auth";
import { useTick } from "../hooks";
import { filmHref } from "../route";
import { refundUntil, STATUS_LABEL } from "../messages";
import { CancelButton } from "./CancelButton";
import { useWallet } from "./Wallet";

interface Props {
  items: MyBooking[];
  loaded: boolean;
  windowSeconds: number;
  isAdmin: boolean;
  onChanged: () => void;
  say: (text: string) => void;
}

export function MyBookingsPage({ items, loaded, windowSeconds, isAdmin, onChanged, say }: Props) {
  useTick(1000);
  const { refresh } = useWallet();
  const current = items.filter((b) => b.status === "held" || b.status === "paid");
  const done = (message: string) => {
    say(message);
    refresh();
    onChanged();
  };
  return (
    <section className="page wallet">
      <div className="wallet-head">
        <h1>{tr("Мои билеты")}</h1>
        <a className="back-link" href="#/profile"><History size={17} aria-hidden="true" /> {tr("История покупок")}</a>
      </div>
      {!loaded ? (
        <p className="lead">{tr("Загружаем…")}</p>
      ) : current.length === 0 ? (
        <div className="empty-wallet">
          <Ticket size={46} strokeWidth={1.45} aria-hidden="true" />
          <h2>{tr("Билетов пока нет")}</h2>
          <p>{tr("Выберите фильм на афише и забронируйте место.")}</p>
          <a className="btn btn--primary" href="#/">{tr("Выбрать фильм")}</a>
        </div>
      ) : (
        <>
          <p className="lead">
            {tr("Бронь можно отменить до конца отсчёта. Возврат билета доступен в течение {0} мин. после оплаты.", Math.round(windowSeconds / 60))}
          </p>
          <ul className="tickets">
            {current.map((b) => {
              const film = getFilm(b.film_id);
              const until = refundUntil(b.paid_at, windowSeconds);
              return (
                <li key={b.id} className={`ticket ticket--${b.status}`}>
                  <img className="ticket-thumbnail" src={film.poster} loading="lazy" alt="" />
                  <div className="ticket-body">
                    <a className="ticket-film" href={filmHref(film.id)}>
                      {film.title} <ArrowUpRight aria-hidden="true" size={18} />
                    </a>
                    <span>{tr("Зал {0}", film.hall)} · {seatLabel(b.seat_id)}</span>
                    <span className="ticket-meta" title={b.id}>{tr("Бронь № {0}", b.id.slice(0, 8))} · {ticketPrice()}</span>
                  </div>
                  <div className="ticket-state">
                    <span className={`badge badge--${b.status}`}>{STATUS_LABEL[b.status]}</span>
                    {b.status === "held" && (
                      <strong className="ticket-clock"><Clock3 size={15} aria-hidden="true" /> {formatClock(secondsLeft(b))}</strong>
                    )}
                    {b.status === "paid" && b.paid_at && (
                      <span className="ticket-meta">
                        {tr("Оплата в {0}", cinemaTime(b.paid_at))}
                        {until ? tr(" · Возврат до {0}", cinemaTime(until)) : isAdmin ? "" : tr(" · Срок возврата прошёл")}
                      </span>
                    )}
                  </div>
                  <span className="ticket-actions">
                    {b.status === "held" && (
                      <>
                        <a className="btn btn--primary btn--small" href={`#/checkout/${b.id}`}>{PAYMENTS_ENABLED ? tr("Оплатить") : tr("Открыть бронь")}</a>
                        <CancelButton filmId={film.id} id={b.id} seatId={b.seat_id} paid={false} label={tr("Отменить")} onDone={done} onError={say} />
                      </>
                    )}
                    {b.status === "paid" && <a className="btn btn--small" href={`#/checkout/${b.id}`}>{tr("Билет и чек")}</a>}
                    {b.status === "paid" && (until || isAdmin) && (
                      <CancelButton filmId={film.id} id={b.id} seatId={b.seat_id} paid onDone={done} onError={say} />
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
