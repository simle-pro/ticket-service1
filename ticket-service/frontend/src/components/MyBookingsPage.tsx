import { formatClock, secondsLeft } from "../api";
import type { MyBooking } from "../auth";
import { useTick } from "../hooks";
import { refundUntil, STATUS_LABEL } from "../messages";
import { CancelButton } from "./CancelButton";

interface Props {
  items: MyBooking[];
  loaded: boolean;
  windowSeconds: number;
  isAdmin: boolean;
  onChanged: () => void;
  say: (text: string) => void;
}

export const hhmm = (t: number | string) => new Date(t).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });

export function MyBookingsPage({ items, loaded, windowSeconds, isAdmin, onChanged, say }: Props) {
  useTick(1000);
  const current = items.filter((b) => b.status === "held" || b.status === "paid");
  const done = (message: string) => {
    say(message);
    onChanged();
  };
  return (
    <section className="page">
      <h1>Мои билеты</h1>
      {!loaded ? (
        <p className="lead">Загружаем…</p>
      ) : current.length === 0 ? (
        <>
          <p className="lead">
            Сейчас у вас нет билетов и неоплаченных броней.
            {items.length > 0 && " Прошлые покупки, отмены и возвраты есть в профиле."}
          </p>
          <div className="checkout-actions">
            <a className="btn btn--primary" href="#/">Выбрать место</a>
            {items.length > 0 && <a className="btn" href="#/profile">История покупок</a>}
          </div>
        </>
      ) : (
        <>
          <p className="lead">
            Неоплаченную бронь можно отменить, пока идёт таймер. Оплаченный билет можно вернуть в течение{" "}
            {Math.round(windowSeconds / 60)} минут после оплаты, деньги вернутся на карту. Вся история есть в{" "}
            <a href="#/profile">профиле</a>.
          </p>
          <ul className="tickets">
            {current.map((b) => {
              const until = refundUntil(b.paid_at, windowSeconds);
              return (
                <li key={b.id} className={`ticket ticket--${b.status}`}>
                  <span className="ticket-seat">{b.seat_id}</span>
                  <span className="ticket-body">
                    <span className="ticket-status">
                      {STATUS_LABEL[b.status]}
                      {b.status === "held" && `, осталось ${formatClock(secondsLeft(b))}`}
                    </span>
                    <span className="ticket-meta">
                      Бронь {b.id.slice(0, 8)}
                      {b.status === "paid" && b.paid_at && `, оплачена в ${hhmm(b.paid_at)}`}
                      {b.status === "paid" && (until ? `. Вернуть можно до ${hhmm(until)}` : isAdmin ? "" : ". Срок возврата прошёл")}
                    </span>
                  </span>
                  <span className="ticket-actions">
                    {b.status === "held" && (
                      <>
                        <a className="btn btn--primary btn--small" href={`#/checkout/${b.id}`}>Оплатить</a>
                        <CancelButton id={b.id} seatId={b.seat_id} paid={false} label="Отменить" onDone={done} onError={say} />
                      </>
                    )}
                    {b.status === "paid" && (until || isAdmin) && (
                      <CancelButton id={b.id} seatId={b.seat_id} paid onDone={done} onError={say} />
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
