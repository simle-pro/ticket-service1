import { useCallback, useMemo, useRef, useState } from "react";
import { api, ApiError, type Seat } from "./api";
import { AdminReset } from "./components/AdminReset";
import { BookingPanel } from "./components/BookingPanel";
import { Hall, Legend, type SeatMark } from "./components/Hall";
import { MyBookings } from "./components/MyBookings";
import { useHashRoute, usePoll } from "./hooks";
import { payError, reserveError, seatsWord } from "./messages";
import { bookings, useBookings } from "./store";

export function App() {
  const route = useHashRoute();
  const saved = useBookings();
  const [seats, setSeats] = useState<Seat[] | null>(null);
  const [seatsDown, setSeatsDown] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(() => bookings.all().find((b) => b.status === "held")?.id ?? null);
  const [pendingSeat, setPendingSeat] = useState<number | null>(null);
  const [payBusy, setPayBusy] = useState(false);
  const [panelError, setPanelError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  const say = useCallback((text: string) => {
    setToast(text);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 6000);
  }, []);

  const loadSeats = useCallback(async () => {
    try {
      setSeats(await api.seats());
      setSeatsDown(false);
    } catch {
      setSeatsDown(true);
    }
  }, []);

  usePoll(loadSeats, 2000, route === "#/");

  // Refresh every booking that can still change. Faster while a payment is being confirmed.
  const open = saved.filter((b) => b.status === "held" && !b.missing).slice(0, 20);
  const paying = open.some((b) => b.paymentStartedAt !== undefined);
  usePoll(
    async () => {
      await Promise.all(
        bookings
          .all()
          .filter((b) => b.status === "held" && !b.missing)
          .slice(0, 20)
          .map(async (b) => {
            try {
              const fresh = await api.booking(b.id);
              bookings.update(b.id, { status: fresh.status, expires_at: fresh.expires_at });
            } catch (err) {
              if (err instanceof ApiError && err.status === 404) bookings.update(b.id, { missing: true });
            }
          }),
      );
    },
    paying ? 1000 : 2500,
    open.length > 0,
  );

  const marks = useMemo(() => {
    const m = new Map<number, SeatMark>();
    for (const b of saved) {
      if (b.missing) continue;
      if (b.status === "held") m.set(b.seat_id, "mine-held");
      else if (b.status === "paid" && !m.has(b.seat_id)) m.set(b.seat_id, "mine-paid");
    }
    // a seat of ours that the hall no longer shows as taken is not ours any more
    if (seats) {
      const status = new Map(seats.map((s) => [s.id, s.status]));
      for (const [id, mark] of m) {
        const now = status.get(id);
        if (now === undefined || (mark === "mine-held" && now !== "held") || (mark === "mine-paid" && now !== "sold")) m.delete(id);
      }
    }
    return m;
  }, [saved, seats]);

  async function pick(seatId: number) {
    const mine = saved.find((b) => b.seat_id === seatId && b.status === "held" && !b.missing);
    if (mine) {
      setSelectedId(mine.id);
      setPanelError(null);
      return;
    }
    setPendingSeat(seatId);
    try {
      const b = await api.reserve(seatId);
      bookings.add(b);
      setSelectedId(b.id);
      setPanelError(null);
    } catch (err) {
      say(reserveError(err, seatId));
    } finally {
      setPendingSeat(null);
      void loadSeats();
    }
  }

  async function pay() {
    const b = bookings.get(selectedId);
    if (!b) return;
    setPayBusy(true);
    setPanelError(null);
    try {
      const fresh = await api.pay(b.id);
      bookings.update(b.id, { status: fresh.status, expires_at: fresh.expires_at, paymentStartedAt: b.paymentStartedAt ?? Date.now() });
    } catch (err) {
      setPanelError(payError(err));
      if (err instanceof ApiError && err.status === 404) bookings.update(b.id, { missing: true });
      try {
        const fresh = await api.booking(b.id);
        bookings.update(b.id, { status: fresh.status, expires_at: fresh.expires_at });
        if (fresh.status !== "held") setPanelError(null); // the panel itself explains paid / expired
      } catch {
        // keep the message above
      }
    } finally {
      setPayBusy(false);
    }
  }

  const selected = saved.find((b) => b.id === selectedId);
  const free = seats?.filter((s) => s.status === "free").length ?? 0;
  const heldNow = open.length;

  return (
    <>
      <header className="top">
        <a className="brand" href="#/">Партер</a>
        <nav aria-label="Разделы">
          <a href="#/" aria-current={route === "#/" ? "page" : undefined}>Зал</a>
          <a href="#/my" aria-current={route === "#/my" ? "page" : undefined}>
            Мои брони{heldNow > 0 && <span className="count" aria-label={`${heldNow} ждут оплаты`}>{heldNow}</span>}
          </a>
          <a href="#/admin" aria-current={route === "#/admin" ? "page" : undefined}>Сброс зала</a>
        </nav>
      </header>

      <main>
        {route === "#/my" ? (
          <MyBookings
            items={saved}
            onOpen={(id) => {
              setSelectedId(id);
              setPanelError(null);
              window.location.hash = "#/";
            }}
          />
        ) : route === "#/admin" ? (
          <AdminReset
            onDone={() => {
              bookings.clear();
              setSelectedId(null);
              setSeats(null);
            }}
          />
        ) : (
          <div className="hall-page">
            <section className="stage" aria-labelledby="hall-title">
              <div className="stage-head">
                <h1 id="hall-title">Выберите место</h1>
                {seats && (
                  <p className="summary">
                    Свободно <strong>{free}</strong> из {seats.length} {seatsWord(seats.length)}
                  </p>
                )}
              </div>
              {seatsDown && (
                <p className="banner" role="status">
                  Нет связи с сервером. Схема может быть устаревшей, пробуем снова каждые 2 секунды.
                </p>
              )}
              {seats ? <Hall seats={seats} marks={marks} pending={pendingSeat} onPick={pick} /> : !seatsDown && <p className="hall-empty">Загружаем схему зала…</p>}
              {seats && seats.length > 0 && <Legend />}
            </section>
            <BookingPanel
              booking={selected}
              busy={payBusy}
              error={panelError}
              onPay={pay}
              onClose={() => {
                setSelectedId(null);
                setPanelError(null);
              }}
            />
          </div>
        )}
      </main>

      <div className="toast-region" aria-live="assertive">
        {toast && (
          <p className="toast" role="alert">
            {toast}
            <button type="button" aria-label="Закрыть" onClick={() => setToast(null)}>×</button>
          </p>
        )}
      </div>
    </>
  );
}
