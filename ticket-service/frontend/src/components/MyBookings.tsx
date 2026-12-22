import { formatClock, secondsLeft } from "../api";
import { useTick } from "../hooks";
import { STATUS_LABEL } from "../messages";
import { bookings, isFinal, type SavedBooking } from "../store";

interface Props {
  items: SavedBooking[];
  onOpen: (id: string) => void;
}

export function MyBookings({ items, onOpen }: Props) {
  useTick(500);

  if (items.length === 0) {
    return (
      <section className="page">
        <h1>Мои брони</h1>
        <p className="lead">Здесь появятся места, которые вы забронируете в этом браузере.</p>
        <a className="btn btn--primary" href="#/">Выбрать место</a>
      </section>
    );
  }

  const finished = items.filter((b) => isFinal(b) || b.missing);

  return (
    <section className="page">
      <h1>Мои брони</h1>
      <p className="lead">Брони из этого браузера. Статусы обновляются сами.</p>
      <ul className="tickets">
        {items.map((b) => {
          const status = b.missing ? "missing" : b.status;
          return (
            <li key={b.id} className={`ticket ticket--${status}`}>
              <span className="ticket-seat">{b.seat_id}</span>
              <span className="ticket-body">
                <span className="ticket-status">
                  {b.missing ? "Удалена при сбросе зала" : STATUS_LABEL[b.status]}
                  {!b.missing && b.status === "held" && `, осталось ${formatClock(secondsLeft(b))}`}
                </span>
                <span className="ticket-meta">
                  Бронь {b.id.slice(0, 8)}, создана {new Date(b.createdAt).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}
                </span>
              </span>
              <span className="ticket-actions">
                {!b.missing && b.status === "held" && (
                  <button type="button" className="btn btn--primary btn--small" onClick={() => onOpen(b.id)}>
                    Оплатить
                  </button>
                )}
                {(isFinal(b) || b.missing) && (
                  <button type="button" className="btn btn--small" onClick={() => bookings.remove(b.id)}>
                    Убрать
                  </button>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      {finished.length > 1 && (
        <button type="button" className="btn btn--quiet" onClick={() => finished.forEach((b) => bookings.remove(b.id))}>
          Убрать завершённые ({finished.length})
        </button>
      )}
    </section>
  );
}
