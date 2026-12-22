import { ArrowLeft, CircleCheck, CreditCard, RotateCcw, TimerOff } from "lucide-react";
import { getFilm, PAYMENTS_ENABLED, PRICE, placeNumber, rowNumber } from "../cinema";
import { useCallback, useState } from "react";
import { ApiError, formatClock, secondsLeft, type Booking } from "../api";
import { me, type MyBooking } from "../auth";
import { CancelButton } from "./CancelButton";
import { usePoll, useTick } from "../hooks";
import { payError, refundUntil } from "../messages";
import { filmHref, paying } from "../route";

interface Props {
  id: string;
  info: MyBooking | undefined;
  windowSeconds: number;
  isAdmin: boolean;
  onChanged: () => void;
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

  const film = getFilm(booking?.film_id ?? info?.film_id);
  const hall = filmHref(film.id);

  if (missing) {
    return (
      <section className="page page--narrow">
        <h1>Бронь не найдена</h1>
        <p className="lead">Её удалили при сбросе зала или она принадлежит другому аккаунту.</p>
        <a className="btn btn--primary" href={info ? hall : "#/"}>{info ? "Выбрать место" : "Все фильмы"}</a>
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
        <div className="ticket-strip">
          <div className="ticket-art">
            <img src={film.poster} alt="" />
            <strong>{film.title}</strong>
          </div>
          <dl className="ticket-location">
            <div><dt>Зал</dt><dd>{film.hall}</dd></div>
            <div><dt>Ряд</dt><dd>{rowNumber(booking.seat_id)}</dd></div>
            <div><dt>Место</dt><dd>{placeNumber(booking.seat_id)}</dd></div>
          </dl>
          <div className="ticket-reference">
            <span title={booking.id}>Бронь № {booking.id.slice(0, 8)}</span>
            <strong>{PRICE}</strong>
          </div>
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
                  <h1>Ждём подтверждения</h1>
                  <p>
                    Статус платежа обновится автоматически.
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
                  <h1>Место забронировано</h1>
                  <p>Сохраним место за вами до конца отсчёта.</p>
                  {PAYMENTS_ENABLED ? (
                    <button type="button" className="btn btn--primary btn--wide" onClick={pay} disabled={busy}>
                      <CreditCard size={19} aria-hidden="true" />
                      {busy ? "Отправляем…" : `Оплатить ${PRICE}`}
                    </button>
                  ) : (
                    <>
                      <p className="hint">Онлайн-оплата пока недоступна.</p>
                      <a className="btn btn--primary btn--wide" href="#/my">Мои билеты</a>
                    </>
                  )}
                </>
              )}
            </>
          ) : booking.status === "paid" ? (
            <>
              <CircleCheck className="result-icon result-icon--paid" aria-hidden="true" />
              <h1>Билет оплачен</h1>
              <p>Покажите номер брони на входе в зал.</p>
              <div className="checkout-actions">
                <a className="btn btn--primary" href="#/my">Мои билеты</a>
                <a className="btn" href={hall}>Купить ещё</a>
              </div>
              {canReturn && (
                <p className="checkout-return">
                  {returnUntil
                    ? `Передумали? Билет можно вернуть до ${new Date(returnUntil).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}.`
                    : "Вы администратор: билет можно вернуть в любое время."}{" "}
                  <CancelButton filmId={film.id} id={booking.id} seatId={booking.seat_id} paid className="link-btn" onDone={cancelled} onError={setError} />
                </p>
              )}
            </>
          ) : booking.status === "cancelled" ? (
            <>
              <RotateCcw className="result-icon" aria-hidden="true" />
              <h1>Бронь отменена</h1>
              <p>
                {info?.refunded_payment
                  ? "Место освобождено. Деньги возвращаются, это займёт несколько минут."
                  : "Место освобождено. Если оплата всё же пройдёт, деньги вернутся автоматически."}
              </p>
              <a className="btn btn--primary" href={hall}>Выбрать место</a>
            </>
          ) : booking.status === "refunded" ? (
            <>
              <RotateCcw className="result-icon" aria-hidden="true" />
              <h1>Деньги возвращены</h1>
              <p>
                {info?.refunded_payment
                  ? "Билет возвращён, деньги вернулись на карту. Место можно выбрать снова."
                  : "Оплата пришла уже после окончания брони или отмены, поэтому мы вернули деньги. Место можно выбрать снова."}
              </p>
              <a className="btn btn--primary" href={hall}>Выбрать место</a>
            </>
          ) : (
            <>
              <TimerOff className="result-icon" aria-hidden="true" />
              <h1>Время вышло</h1>
              <p>Место освобождено. Если вы успели заплатить, деньги вернутся автоматически.</p>
              <a className="btn btn--primary" href={hall}>Выбрать другое место</a>
            </>
          )}
          {booking.status === "held" && left > 0 && (
            <CancelButton filmId={film.id} id={booking.id} seatId={booking.seat_id} paid={false} className="btn btn--quiet" onDone={cancelled} onError={setError} />
          )}
          {error && <p className="panel-error" role="alert">{error}</p>}
        </div>
      </div>
      <a className="back-link" href={hall}><ArrowLeft size={17} aria-hidden="true" /> К схеме зала</a>
    </section>
  );
}
