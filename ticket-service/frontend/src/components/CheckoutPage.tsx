import { tr } from "../i18n";
import { locale } from "../preferences";
import { ArrowLeft, ArrowRight, Check, CircleCheck, Clock3, Copy, CreditCard, Printer, RotateCcw, TimerOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, formatClock, secondsLeft, type Booking, type Receipt } from "../api";
import { me, type MyBooking } from "../auth";
import { cinemaTime, getFilm, nextShow, placeNumber, rowNumber, ticketPrice } from "../cinema";
import { usePoll, useTick } from "../hooks";
import { payError, refundUntil } from "../messages";
import { filmHref, go, paying } from "../route";
import { cinemaHref, cinemaSite, paymentHref, paymentSite } from "../sites";
import { CancelButton } from "./CancelButton";
import { money, useWallet } from "./Wallet";

interface Props {
  id: string;
  paymentStep: boolean;
  info?: MyBooking;
  windowSeconds?: number;
  isAdmin?: boolean;
  onChanged?: () => void;
  say?: (text: string) => void;
}

function CopyCode({ code, id }: { code: string; id: string }) {
  const field = useRef<HTMLInputElement>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // A browser may restore this page from its back-forward cache after checkout.
    const finish = () => setBusy(false);
    window.addEventListener("pageshow", finish);
    return () => window.removeEventListener("pageshow", finish);
  }, []);

  async function copy() {
    setError("");
    try {
      await navigator.clipboard.writeText(code);
    } catch {
      field.current?.focus();
      field.current?.select();
      if (!document.execCommand?.("copy")) {
        setError(tr("Выделите и скопируйте код вручную."));
        return;
      }
    }
    setCopied(true);
  }

  async function proceed() {
    if (!cinemaSite) return go(`#/pay/${id}`);
    setBusy(true);
    try {
      const { ticket } = await me.handoff(id);
      location.assign(paymentHref(id, ticket));
    } catch {
      setBusy(false);
      setError(tr("Не удалось открыть оплату. Проверьте связь и попробуйте снова."));
    }
  }

  return <>
    <h1>{tr("Место забронировано")}</h1>
    <p>{tr("Скопируйте код и введите его на странице оплаты.")}</p>
    <div className="copy-code">
      <input aria-label={tr("Код оплаты")} readOnly value={code} ref={field} onFocus={event => event.target.select()} />
      <button type="button" onClick={copy} aria-live="polite" data-copied={copied}>
        {copied ? <><Check size={17} />{tr("Скопировано")}</> : <><Copy size={17} />{tr("Скопировать код")}</>}
      </button>
    </div>
    <button type="button" className="btn btn--primary" onClick={proceed} disabled={busy}>
      {busy ? tr("Открываем…") : tr("Перейти к оплате")} <ArrowRight size={18} />
    </button>
    {error && <p className="panel-error" role="alert">{error}</p>}
  </>;
}

function PaymentForm({ id, busy, pay }: { id: string; busy: boolean; pay: (code: string) => void }) {
  const { card, open } = useWallet();
  const [code, setCode] = useState("");
  const valid = /^\d{10}$/.test(code);
  const short = card && card.balance < card.amount;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (valid && !busy && !short) pay(code);
  }

  return <>
    <h1>{tr("Оплата билета")}</h1>
    {card?.is_demo && <div className="payment-card">
      <CreditCard size={24} aria-hidden="true" />
      <div>{tr("Демо-карта ••")} {card.last4}<strong>{money(card.balance)}</strong></div>
      <button type="button" className="link-btn" onClick={open}>{tr("Пополнить")}</button>
    </div>}
    {short && <p className="form-error" role="alert">{tr("Для оплаты не хватает {0}.", money(card.amount - card.balance))}</p>}
    <form className="form payment-form" onSubmit={submit}>
      <label>{tr("Код из брони")}
        <input type="text" autoComplete="one-time-code" inputMode="numeric" required pattern="[0-9]{10}"
          placeholder={tr("10 цифр")} value={code} disabled={busy}
          onChange={e => setCode(e.target.value.replace(/\D/g, "").slice(0, 10))} />
      </label>
      <button className="btn btn--primary" disabled={!valid || busy || !!short}>
        {busy ? tr("Проверяем…") : tr("Оплатить {0}", card ? money(card.amount) : ticketPrice())}
      </button>
    </form>
    <a className="back-link" href={cinemaHref(`#/checkout/${id}`)}><ArrowLeft size={15} /> {tr("Вернуться к коду")}</a>
  </>;
}

function PaymentReceipt({ receipt }: { receipt: Receipt }) {
  const when = new Date(receipt.paid_at).toLocaleString(locale(), {
    timeZone: "Asia/Dushanbe", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
  return <>
    <dl className="receipt">
      <div><dt>{tr("Оплата · Душанбе")}</dt><dd>{when}</dd></div>
      <div><dt>{tr("Демо-карта")}</dt><dd>•••• {receipt.last4}</dd></div>
      <div><dt>{tr("Номер заказа")}</dt><dd>{receipt.booking_id}</dd></div>
      <div><dt>{tr("Номер платежа")}</dt><dd>{receipt.payment_id}</dd></div>
      <div><dt>{tr("Итого")}</dt><dd>{money(receipt.amount)}</dd></div>
    </dl>
    <p className="hint">{tr("Демонстрационный чек · Партер")}</p>
    <div className="checkout-actions">
      <button type="button" className="btn btn--primary" onClick={() => window.print()}><Printer size={17} />{tr("Печать / PDF")}</button>
      <a className="btn" href={cinemaHref("#/my")}>{tr("Мои билеты")}</a>
    </div>
  </>;
}

export function CheckoutPage({ id, paymentStep, info, windowSeconds = 0, isAdmin = false, onChanged, say }: Props) {
  useTick(500);
  const { card, refresh } = useWallet();
  const [booking, setBooking] = useState<Booking | null>(null);
  const [missing, setMissing] = useState(false);
  const [offline, setOffline] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paymentError, setPaymentError] = useState<unknown>(null);
  const sequence = useRef(0);
  const startedAt = paying.get(id);
  const status = booking?.status;

  const load = useCallback(async () => {
    const current = ++sequence.current;
    try {
      const value = await me.booking(id);
      if (current !== sequence.current) return;
      setBooking(value);
      setOffline(false);
    } catch (err) {
      if (current !== sequence.current) return;
      if (err instanceof ApiError && (err.status === 404 || err.status === 403)) setMissing(true);
      else setOffline(true);
    }
  }, [id]);

  const waiting = status === "held";
  const gettingReceipt = status === "paid" && !booking?.receipt && booking?.payment_status === "processing";
  usePoll(load, startedAt || gettingReceipt ? 1000 : 2500, !missing && (!booking || waiting || gettingReceipt));
  useEffect(() => {
    if (status && status !== "held") {
      refresh();
      onChanged?.();
      setError(null);
      setPaymentError(null);
    }
  }, [status, refresh, onChanged]);
  useEffect(() => {
    if (info && status && info.status !== status) void load();
  }, [info?.status, status, load]);

  async function pay(code: string) {
    setBusy(true);
    setPaymentError(null);
    try {
      await me.pay(id, code);
      paying.mark(id);
    } catch (err) {
      setPaymentError(err);
    } finally {
      await load();
      refresh();
      setBusy(false);
    }
  }

  const film = getFilm(booking?.film_id ?? info?.film_id);
  const hall = cinemaHref(filmHref(film.id));
  if (missing) {
    return <section className="page page--narrow">
      <h1>{tr("Бронь не найдена")}</h1>
      <p className="lead">{tr("Вернитесь к своим билетам и откройте бронь ещё раз.")}</p>
      <a className="btn btn--primary" href={cinemaHref("#/my")}>{tr("Мои билеты")}</a>
    </section>;
  }
  if (!booking) return <p className="hall-empty">{offline ? tr("Нет связи с сервером. Пробуем снова…") : tr("Загружаем бронь…")}</p>;

  const cancelled = (message: string) => {
    say?.(message);
    void load();
  };
  const returnUntil = isAdmin ? null : refundUntil(info?.paid_at ?? null, windowSeconds);
  const canReturn = !paymentSite && booking.status === "paid" && (isAdmin || returnUntil !== null);
  const left = secondsLeft(booking);
  const pending = startedAt && Date.now() - startedAt < 20_000 && booking.payment_status !== "failed";
  const bookedAt = booking.created_at ?? info?.created_at ?? booking.paid_at;
  const show = nextShow(bookedAt ? Date.parse(bookedAt) : undefined, film.time);
  const price = booking.receipt?.amount ?? card?.amount;

  return (
    <section className={`checkout checkout--${booking.status}`}>
      <div className="checkout-ticket">
        <div className="ticket-strip">
          <div className="ticket-art">
            <img src={film.poster} alt="" />
            <div><strong>{film.title}</strong><p>{show.date} · {film.time} {tr("· Душанбе")}</p></div>
          </div>
          <dl className="ticket-location">
            <div><dt>{tr("Зал")}</dt><dd>{film.hall}</dd></div>
            <div><dt>{tr("Ряд")}</dt><dd>{rowNumber(booking.seat_id)}</dd></div>
            <div><dt>{tr("Место")}</dt><dd>{placeNumber(booking.seat_id)}</dd></div>
          </dl>
          <div className="ticket-reference">
            <span title={booking.id}>{tr("Бронь № {0}", booking.id.slice(0, 8))}</span>
            <strong>{price === undefined ? ticketPrice() : money(price)}</strong>
          </div>
        </div>

        <div className="checkout-body">
          {booking.status === "held" ? <>
            <span className="checkout-clock" role="timer"><Clock3 size={17} />{tr("До конца брони")} {formatClock(left)}</span>
            {pending || !left ? <>
              <h1>{pending ? tr("Ждём подтверждения") : tr("Время вышло")}</h1>
              <p>{tr("Статус обновится автоматически.")}</p>
            </> : paymentStep ? (
              <PaymentForm id={id} busy={busy} pay={pay} />
            ) : booking.payment_code ? (
              <CopyCode code={booking.payment_code} id={id} />
            ) : <>
              <h1>{tr("Место забронировано")}</h1>
              <p>{tr("Код оплаты недоступен. Отмените бронь и выберите место заново.")}</p>
            </>}
            {!paymentSite && !paymentStep && !pending && left > 0 && (
              <CancelButton filmId={film.id} id={id} seatId={booking.seat_id} paid={false} className="btn btn--quiet" onDone={cancelled} onError={setError} />
            )}
          </> : booking.status === "paid" ? <>
            <CircleCheck className="result-icon result-icon--paid" aria-hidden="true" />
            <h1>{tr("Билет оплачен")}</h1>
            {booking.receipt ? <PaymentReceipt receipt={booking.receipt} /> : <>
              <p role="status">{gettingReceipt ? tr("Загружаем чек…") : tr("Билет сохранён в разделе «Мои билеты».")}</p>
              <a className="btn" href={cinemaHref("#/my")}>{tr("Мои билеты")}</a>
            </>}
            {canReturn && <p className="checkout-return">
              {returnUntil
                ? tr("Билет можно вернуть до {0}.", cinemaTime(returnUntil))
                : tr("Администратор может вернуть билет в любое время.")}{" "}
              <CancelButton filmId={film.id} id={id} seatId={booking.seat_id} paid className="link-btn" onDone={cancelled} onError={setError} />
            </p>}
          </> : <>
            {booking.status === "expired" ? <TimerOff className="result-icon" /> : <RotateCcw className="result-icon" />}
            <h1>{booking.status === "cancelled" ? tr("Бронь отменена") : booking.status === "refunded" ? tr("Деньги возвращены") : tr("Время вышло")}</h1>
            <p>{booking.status === "refunded" ? tr("Деньги вернулись на карту.") : info?.refunded_payment ? tr("Деньги возвращаются на карту.") : tr("Место освобождено.")}</p>
            <a className="btn btn--primary" href={hall}>{tr("Выбрать место")}</a>
          </>}
          {offline && <p className="panel-error" role="alert">{tr("Потеряна связь. Пробуем снова…")}</p>}
          {paymentError != null && <p className="panel-error" role="alert">{payError(paymentError)}</p>}
          {error && <p className="panel-error" role="alert">{error}</p>}
        </div>
      </div>
      <a className="back-link" href={hall}><ArrowLeft size={17} aria-hidden="true" /> {tr("К схеме зала")}</a>
    </section>
  );
}
