import { useEffect, useRef } from "react";
import { formatClock, secondsLeft } from "../api";
import { useTick } from "../hooks";
import type { SavedBooking } from "../store";

interface Props {
  booking: SavedBooking | undefined;
  busy: boolean; // a request for this booking is in flight
  error: string | null;
  onPay: () => void;
  onClose: () => void;
}

const SLOW_CONFIRM_SECONDS = 20;

export function BookingPanel({ booking, busy, error, onPay, onClose }: Props) {
  useTick(250);
  const ref = useRef<HTMLElement>(null);
  const id = booking?.id;
  useEffect(() => {
    // on a phone the panel is below the hall: bring the new booking into view
    if (id && window.matchMedia("(max-width: 900px)").matches) ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [id]);

  if (!booking) {
    return (
      <aside ref={ref} className="panel panel--empty" aria-live="polite">
        <h2>Билет ещё не выбран</h2>
        <p>
          Нажмите на свободное место на схеме. Мы придержим его, чтобы вы успели оплатить, а таймер покажет,
          сколько времени осталось.
        </p>
      </aside>
    );
  }

  // the clock estimate is accurate to about a second: never show more than the hold itself
  const left = Math.min(secondsLeft(booking), booking.holdSeconds);
  const share = Math.min(1, left / Math.max(1, booking.holdSeconds));
  const paying = booking.paymentStartedAt !== undefined;
  const waited = paying ? (Date.now() - booking.paymentStartedAt!) / 1000 : 0;

  return (
    <aside ref={ref} className={`panel panel--${booking.status}`} aria-live="polite">
      <div className="stub">
        <p className="stub-seat">
          <span>Место</span>
          <strong>{booking.seat_id}</strong>
        </p>
        <p className="stub-id" title={booking.id}>Бронь {booking.id.slice(0, 8)}</p>
      </div>

      {booking.missing ? (
        <>
          <h2>Брони больше нет</h2>
          <p>Зал сбросили, и эта бронь удалена. Выберите место заново.</p>
          <button type="button" className="btn" onClick={onClose}>Выбрать другое место</button>
        </>
      ) : booking.status === "held" ? (
        <>
          <div className="timer" role="timer" aria-label={`Осталось ${formatClock(left)}`}>
            <svg viewBox="0 0 120 120" aria-hidden="true">
              <circle cx="60" cy="60" r="52" className="timer-track" />
              <circle
                cx="60"
                cy="60"
                r="52"
                className="timer-left"
                style={{ strokeDashoffset: `${(1 - share) * 326.7}` }}
              />
            </svg>
            <span className="timer-digits">{formatClock(left)}</span>
          </div>

          {paying ? (
            <>
              <h2>Ждём подтверждение оплаты</h2>
              <p>
                Платёжная система обрабатывает платёж. Статус обновится сам, страницу можно не перезагружать.
                {waited > SLOW_CONFIRM_SECONDS &&
                  " Подтверждение задерживается. Если деньги спишутся после окончания брони, мы вернём их автоматически."}
              </p>
              <button type="button" className="btn btn--primary" onClick={onPay} disabled={busy || left === 0}>
                {busy ? "Отправляем…" : "Оплатить ещё раз"}
              </button>
              <p className="hint">Повторное нажатие не спишет деньги второй раз.</p>
            </>
          ) : left === 0 ? (
            <>
              <h2>Время вышло</h2>
              <p>Проверяем статус брони…</p>
            </>
          ) : (
            <>
              <h2>Место ваше, пока идёт таймер</h2>
              <p>Оплатите до конца отсчёта. Потом место освободится для других.</p>
              <button type="button" className="btn btn--primary" onClick={onPay} disabled={busy}>
                {busy ? "Отправляем…" : "Оплатить"}
              </button>
            </>
          )}
        </>
      ) : booking.status === "paid" ? (
        <>
          <h2>Оплачено</h2>
          <p>Билет на место {booking.seat_id} ваш. Покажите номер брони на входе.</p>
          <button type="button" className="btn" onClick={onClose}>Купить ещё одно место</button>
        </>
      ) : booking.status === "refunded" ? (
        <>
          <h2>Деньги возвращены</h2>
          <p>Оплата пришла уже после окончания брони, поэтому мы вернули деньги. Место можно выбрать снова.</p>
          <button type="button" className="btn" onClick={onClose}>Выбрать место</button>
        </>
      ) : (
        <>
          <h2>Время на оплату вышло</h2>
          <p>Место освобождено. Если вы успели заплатить, деньги вернутся автоматически.</p>
          <button type="button" className="btn" onClick={onClose}>Выбрать другое место</button>
        </>
      )}

      {error && <p className="panel-error" role="alert">{error}</p>}
    </aside>
  );
}
