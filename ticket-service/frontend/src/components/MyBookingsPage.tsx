import { formatClock, secondsLeft } from "../api";
import type { MyBooking } from "../auth";
import { useTick } from "../hooks";
import { STATUS_LABEL } from "../messages";

export function MyBookingsPage({ items, loaded }: { items: MyBooking[]; loaded: boolean }) {
  useTick(500);
  return (
    <section className="page">
      <h1>Мои брони</h1>
      {!loaded ? (
        <p className="lead">Загружаем…</p>
      ) : items.length === 0 ? (
        <>
          <p className="lead">Здесь появятся места, которые вы забронируете.</p>
          <a className="btn btn--primary" href="#/">Выбрать место</a>
        </>
      ) : (
        <>
          <p className="lead">Брони вашего аккаунта на всех устройствах. Статусы обновляются сами.</p>
          <ul className="tickets">
            {items.map((b) => (
              <li key={b.id} className={`ticket ticket--${b.status}`}>
                <span className="ticket-seat">{b.seat_id}</span>
                <span className="ticket-body">
                  <span className="ticket-status">
                    {STATUS_LABEL[b.status]}
                    {b.status === "held" && `, осталось ${formatClock(secondsLeft(b))}`}
                  </span>
                  <span className="ticket-meta">
                    Бронь {b.id.slice(0, 8)}, {new Date(b.created_at).toLocaleString("ru-RU", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })}
                  </span>
                </span>
                <span className="ticket-actions">
                  {b.status === "held" && (
                    <a className="btn btn--primary btn--small" href={`#/checkout/${b.id}`}>Оплатить</a>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
