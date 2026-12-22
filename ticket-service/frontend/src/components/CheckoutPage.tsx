import { useCallback, useState } from "react";
import { ApiError, formatClock, secondsLeft, type Booking } from "../api";
import { me, type MyBooking } from "../auth";
import { CancelButton } from "./CancelButton";
import { usePoll, useTick } from "../hooks";
import { payError, refundUntil } from "../messages";
import { paying } from "../route";

interface Props {
  id: string;
  info: MyBooking | undefined; // the same booking from "my bookings": payment time for the refund window
  windowSeconds: number;
  isAdmin: boolean;
  onChanged: () => void; // refresh the header timer and "my bookings"
  say: (text: string) => void;
}

const SLOW_CONFIRM_SECONDS = 20;

export function CheckoutPage({ id, info, windowSeconds, isAdmin, onChanged, say }: Props) {
  useTick(250);
  const [booking, setBooking] = useState<Booking | null>(null);
  const [holdSeconds, setHoldSeconds] = useState<number | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const startedAt = paying.get(id);

  const load = useCallback(async () => {
    try {
      const b = await me.booking(id);
      setBooking((prev) => {
        if (prev && prev.status !== b.status) onChanged();
        return b;
      });
      // the first look at a fresh booking tells how long the hold is (for the ring)
      setHoldSeconds((h) => h ?? Math.max(secondsLeft(b), 1));
      setMissing(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) setMissing(true);
    }
  }, [id, onChanged]);

  const waiting = booking?.status === "held";
  usePoll(load, startedAt ? 1000 : 2500, !missing && (booking === null || waiting));

  async function pay() {
    setBusy(true);
    setError(null);
    try {
      const b = await me.pay(id);
      paying.mark(id);
      setBooking(b);
    } catch (err) {
      setError(payError(err));
      await load();
    } finally {
      setBusy(false);
      onChanged();
    }
  }

  if (missing) {
    return (
      <section className="page page--narrow">
        <h1>Бронь не найдена</h1>
        <p className="lead">Её удалили при сбросе зала или она принадлежит другому аккаунту.</p>
        <a className="btn btn--primary" href="#/">Выбрать место</a>
      </section>
    );
  }
  if (!booking) return <p className="hall-empty">Загружаем бронь…</p>;

  const cancelled = (message: string) => {
    say(message);
    onChanged();
    void load();
  };
  const returnUntil = isAdmin ? null : refundUntil(info?.paid_at ?? null, windowSeconds);
  const canReturn = booking.status === "paid" && (isAdmin || returnUntil !== null);

  const left = Math.min(secondsLeft(booking), holdSeconds ?? Infinity);
  const share = holdSeconds ? Math.min(1, left / holdSeconds) : 1;
  const waited = startedAt ? (Date.now() - startedAt) / 1000 : 0;

  return (
    <section className={`checkout checkout--${booking.status}`}>
      <div className="checkout-ticket">
        <div className="stub">
          <p className="stub-seat">
            <span>Место</span>
            <strong>{booking.seat_id}</strong>
          </p>
          <p className="stub-id" title={booking.id}>Бронь {booking.id.slice(0, 8)}</p>
        </div>

        <div className="checkout-body" aria-live="polite">
          {booking.status === "held" ? (
            <>
              <div className="timer timer--big" role="timer" aria-label={`Осталось ${formatClock(left)}`}>
                <svg viewBox="0 0 120 120" aria-hidden="true">
                  <circle cx="60" cy="60" r="52" className="timer-track" />
                  <circle cx="60" cy="60" r="52" className="timer-left" style={{ strokeDashoffset: `${(1 - share) * 326.7}` }} />
                </svg>
                <span className="timer-digits">{formatClock(left)}</span>
              </div>
              {startedAt ? (
                <>
                  <h1>Ждём подтверждение оплаты</h1>
                  <p>
                    Платёжная система обрабатывает платёж. Статус обновится сам. Можно уйти с этой страницы, таймер
                    останется в шапке сайта.
                    {waited > SLOW_CONFIRM_SECONDS &&
                      " Подтверждение задерживается. Если деньги спишутся после окончания брони, мы вернём их автоматически."}
                  </p>
                  <button type="button" className="btn btn--primary" onClick={pay} disabled={busy || left === 0}>
                    {busy ? "Отправляем…" : "Оплатить ещё раз"}
                  </button>
                  <p className="hint">Повторное нажатие не спишет деньги второй раз.</p>
                </>
              ) : left === 0 ? (
                <>
                  <h1>Время вышло</h1>
                  <p>Проверяем статус брони…</p>
                </>
              ) : (
                <>
                  <h1>Оплатите билет</h1>
                  <p>Место держится за вами, пока идёт таймер. Можно перейти на другую страницу, таймер будет виден в шапке.</p>
                  <button type="button" className="btn btn--primary btn--wide" onClick={pay} disabled={busy}>
                    {busy ? "Отправляем…" : "Оплатить"}
                  </button>
                </>
              )}
            </>
          ) : booking.status === "paid" ? (
            <>
              <h1>Оплачено</h1>
              <p>Билет на место {booking.seat_id} ваш. Покажите номер брони на входе.</p>
              <div className="checkout-actions">
                <a className="btn btn--primary" href="#/my">Мои билеты</a>
                <a className="btn" href="#/">Купить ещё</a>
              </div>
              {canReturn && (
                <p className="checkout-return">
                  {returnUntil
                    ? `Передумали? Билет можно вернуть до ${new Date(returnUntil).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}.`
                    : "Вы администратор: билет можно вернуть в любое время."}{" "}
                  <CancelButton id={booking.id} seatId={booking.seat_id} paid className="link-btn" onDone={cancelled} onError={setError} />
                </p>
              )}
            </>
          ) : booking.status === "cancelled" ? (
            <>
              <h1>Бронь отменена</h1>
              <p>
                {info?.refunded_payment
                  ? "Место освобождено. Деньги возвращаются, это займёт несколько минут."
                  : "Место освобождено. Если оплата всё же пройдёт, деньги вернутся автоматически."}
              </p>
              <a className="btn btn--primary" href="#/">Выбрать место</a>
            </>
          ) : booking.status === "refunded" ? (
            <>
              <h1>Деньги возвращены</h1>
              <p>
                {info?.refunded_payment
                  ? "Билет возвращён, деньги вернулись на карту. Место можно выбрать снова."
                  : "Оплата пришла уже после окончания брони или отмены, поэтому мы вернули деньги. Место можно выбрать снова."}
              </p>
              <a className="btn btn--primary" href="#/">Выбрать место</a>
            </>
          ) : (
            <>
              <h1>Время на оплату вышло</h1>
              <p>Место освобождено. Если вы успели заплатить, деньги вернутся автоматически.</p>
              <a className="btn btn--primary" href="#/">Выбрать другое место</a>
            </>
          )}
          {booking.status === "held" && left > 0 && (
            <CancelButton id={booking.id} seatId={booking.seat_id} paid={false} className="btn btn--quiet" onDone={cancelled} onError={setError} />
          )}
          {error && <p className="panel-error" role="alert">{error}</p>}
        </div>
      </div>
      <a className="back-link" href="#/">Вернуться к схеме зала</a>
    </section>
  );
}
