import { ArrowLeft, ArrowRight, Check, CircleCheck, Clock3, Copy, CreditCard, Printer, RotateCcw, TimerOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, formatClock, secondsLeft, type Booking, type Receipt } from "../api";
import { me, type MyBooking } from "../auth";
import { getFilm, nextShow, placeNumber, rowNumber, PRICE } from "../cinema";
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
        setError("Выделите и скопируйте код вручную.");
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
      setError("Не удалось открыть оплату. Проверьте связь и попробуйте снова.");
    }
  }

  return <>
    <h1>Место забронировано</h1>
    <p>Скопируйте код и введите его на странице оплаты.</p>
    <div className="copy-code">
      <input aria-label="Код оплаты" readOnly value={code} ref={field} onFocus={event => event.target.select()} />
      <button type="button" onClick={copy} aria-live="polite" data-copied={copied}>
        {copied ? <><Check size={17} />Скопировано</> : <><Copy size={17} />Скопировать код</>}
      </button>
    </div>
    <button type="button" className="btn btn--primary" onClick={proceed} disabled={busy}>
      {busy ? "Открываем…" : "Перейти к оплате"} <ArrowRight size={18} />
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
    <h1>Оплата билета</h1>
    {card?.is_demo && <div className="payment-card">
      <CreditCard size={24} aria-hidden="true" />
      <div>Демо-карта •• {card.last4}<strong>{money(card.balance)}</strong></div>
      <button type="button" className="link-btn" onClick={open}>Пополнить</button>
    </div>}
    {short && <p className="form-error" role="alert">Для оплаты не хватает {money(card.amount - card.balance)}.</p>}
    <form className="form payment-form" onSubmit={submit}>
      <label>Код из брони
        <input type="text" autoComplete="one-time-code" inputMode="numeric" required pattern="[0-9]{10}"
          placeholder="10 цифр" value={code} disabled={busy}
          onChange={e => setCode(e.target.value.replace(/\D/g, "").slice(0, 10))} />
      </label>
      <button className="btn btn--primary" disabled={!valid || busy || !!short}>
        {busy ? "Проверяем…" : `Оплатить ${card ? money(card.amount) : PRICE}`}
      </button>
    </form>
    <a className="back-link" href={cinemaHref(`#/checkout/${id}`)}><ArrowLeft size={15} /> Вернуться к коду</a>
  </>;
}

function PaymentReceipt({ receipt }: { receipt: Receipt }) {
  const when = new Date(receipt.paid_at).toLocaleString("ru-RU", {
    timeZone: "Asia/Dushanbe", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
  return <>
    <dl className="receipt">
      <div><dt>Оплата · Душанбе</dt><dd>{when}</dd></div>
      <div><dt>Демо-карта</dt><dd>•••• {receipt.last4}</dd></div>
      <div><dt>Номер заказа</dt><dd>{receipt.booking_id}</dd></div>
      <div><dt>Номер платежа</dt><dd>{receipt.payment_id}</dd></div>
      <div><dt>Итого</dt><dd>{money(receipt.amount)}</dd></div>
    </dl>
    <p className="hint">Демонстрационный чек · Партер</p>
    <div className="checkout-actions">
      <button type="button" className="btn btn--primary" onClick={() => window.print()}><Printer size={17} />Печать / PDF</button>
      <a className="btn" href={cinemaHref("#/my")}>Мои билеты</a>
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
    }
  }, [status, refresh, onChanged]);
  useEffect(() => {
    if (info && status && info.status !== status) void load();
  }, [info?.status, status, load]);

  async function pay(code: string) {
    setBusy(true);
    setError(null);
    try {
      await me.pay(id, code);
      paying.mark(id);
    } catch (err) {
      setError(payError(err));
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
      <h1>Бронь не найдена</h1>
      <p className="lead">Вернитесь к своим билетам и откройте бронь ещё раз.</p>
      <a className="btn btn--primary" href={cinemaHref("#/my")}>Мои билеты</a>
    </section>;
  }
  if (!booking) return <p className="hall-empty">{offline ? "Нет связи с сервером. Пробуем снова…" : "Загружаем бронь…"}</p>;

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
            <div><strong>{film.title}</strong><p>{show.date} · {film.time} · Душанбе</p></div>
          </div>
          <dl className="ticket-location">
            <div><dt>Зал</dt><dd>{film.hall}</dd></div>
            <div><dt>Ряд</dt><dd>{rowNumber(booking.seat_id)}</dd></div>
            <div><dt>Место</dt><dd>{placeNumber(booking.seat_id)}</dd></div>
          </dl>
          <div className="ticket-reference">
            <span title={booking.id}>Бронь № {booking.id.slice(0, 8)}</span>
            <strong>{price === undefined ? PRICE : money(price)}</strong>
          </div>
        </div>

        <div className="checkout-body">
          {booking.status === "held" ? <>
            <span className="checkout-clock" role="timer"><Clock3 size={17} />До конца брони {formatClock(left)}</span>
            {pending || !left ? <>
              <h1>{pending ? "Ждём подтверждения" : "Время вышло"}</h1>
              <p>Статус обновится автоматически.</p>
            </> : paymentStep ? (
              <PaymentForm id={id} busy={busy} pay={pay} />
            ) : booking.payment_code ? (
              <CopyCode code={booking.payment_code} id={id} />
            ) : <>
              <h1>Место забронировано</h1>
              <p>Код оплаты недоступен. Отмените бронь и выберите место заново.</p>
            </>}
            {!paymentSite && !paymentStep && !pending && left > 0 && (
              <CancelButton filmId={film.id} id={id} seatId={booking.seat_id} paid={false} className="btn btn--quiet" onDone={cancelled} onError={setError} />
            )}
          </> : booking.status === "paid" ? <>
            <CircleCheck className="result-icon result-icon--paid" aria-hidden="true" />
            <h1>Билет оплачен</h1>
            {booking.receipt ? <PaymentReceipt receipt={booking.receipt} /> : <>
              <p role="status">{gettingReceipt ? "Загружаем чек…" : "Билет сохранён в разделе «Мои билеты»."}</p>
              <a className="btn" href={cinemaHref("#/my")}>Мои билеты</a>
            </>}
            {canReturn && <p className="checkout-return">
              {returnUntil
                ? `Билет можно вернуть до ${new Date(returnUntil).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}.`
                : "Администратор может вернуть билет в любое время."}{" "}
              <CancelButton filmId={film.id} id={id} seatId={booking.seat_id} paid className="link-btn" onDone={cancelled} onError={setError} />
            </p>}
          </> : <>
            {booking.status === "expired" ? <TimerOff className="result-icon" /> : <RotateCcw className="result-icon" />}
            <h1>{booking.status === "cancelled" ? "Бронь отменена" : booking.status === "refunded" ? "Деньги возвращены" : "Время вышло"}</h1>
            <p>{booking.status === "refunded" ? "Деньги вернулись на карту." : info?.refunded_payment ? "Деньги возвращаются на карту." : "Место освобождено."}</p>
            <a className="btn btn--primary" href={hall}>Выбрать место</a>
          </>}
          {offline && <p className="panel-error" role="alert">Потеряна связь. Пробуем снова…</p>}
          {error && <p className="panel-error" role="alert">{error}</p>}
        </div>
      </div>
      <a className="back-link" href={hall}><ArrowLeft size={17} aria-hidden="true" /> К схеме зала</a>
    </section>
  );
}
