import { tr } from "./i18n";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, secondsLeft, type Booking, type Seat } from "./api";
import { auth, me, ownCancels, useSession, type MyBooking } from "./auth";
import { ANDROID_APP, getFilm, seatLabel, type Film } from "./cinema";
import { AdminPage } from "./components/admin/AdminPage";
import { AuthPage } from "./components/AuthPage";
import { Catalog } from "./components/Catalog";
import { CheckoutPage } from "./components/CheckoutPage";
import { Hall, type SeatMark } from "./components/Hall";
import { Header } from "./components/Header";
import { MyBookingsPage } from "./components/MyBookingsPage";
import { ProfilePage } from "./components/ProfilePage";
import { usePoll } from "./hooks";
import { RacePage } from "./components/RacePage";
import { WalletProvider } from "./components/Wallet";
import { cinemaSite } from "./sites";
import { cancelError, reserveError } from "./messages";
import { go, loginHref, useRoute } from "./route";
import { Snowfall, useDisplay } from "./components/Preferences";

export function App() {
  const winter = useDisplay();
  const route = useRoute();
  const session = useSession();
  const user = session?.user ?? null;
  const isAdmin = !ANDROID_APP && user?.role === "admin";

  const film = route.page === "hall" ? getFilm(Number(route.param)) : null;
  const [guestFailed, setGuestFailed] = useState(false);
  const [mine, setMine] = useState<MyBooking[]>([]);
  const [mineLoaded, setMineLoaded] = useState(false);
  const [cancelWindow, setCancelWindow] = useState(1200);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const previous = useRef(new Map<string, string>());
  const mineRequest = useRef(0);

  const say = useCallback((text: string) => {
    setToast(text);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 6000);
  }, []);

  useEffect(() => {
    if ((!user || user.guest) && route.page === "admin") {
      go(loginHref(window.location.hash || "#/"));
    } else if (user && !isAdmin && route.page === "admin") {
      go("#/");
    } else if (user && !user.guest && (route.page === "login" || route.page === "register")) {
      go(route.next && route.next.startsWith("#/") ? route.next : "#/");
    }
  }, [user, isAdmin, route.page, route.next]);

  const autoGuest = !user && !["admin", "login", "register"].includes(route.page);
  usePoll(async () => {
    try {
      await auth.guest();
      setGuestFailed(false);
    } catch {
      setGuestFailed(true);
    }
  }, 8000, autoGuest);
  usePoll(() => auth.refresh(), 30_000, !!user);

  const loadMine = useCallback(async () => {
    const token = auth.get()?.token;
    if (!token) return;
    const request = ++mineRequest.current;
    try {
      const { bookings: list, cancel_window_seconds } = await me.bookings();
      if (request !== mineRequest.current || token !== auth.get()?.token) return;
      setCancelWindow(cancel_window_seconds);
      for (const b of list) {
        const was = previous.current.get(b.id);
        if (was === b.status || !was) continue;
        const location = `«${getFilm(b.film_id).title}» · ${seatLabel(b.seat_id)}`;
        if (was === "held" && b.status === "paid") say(tr("Билет оплачен. {0}.", location));
        if (was === "held" && b.status === "expired") say(tr("Время брони вышло. {0}.", location));
        if (was === "held" && b.status === "refunded" && !b.refunded_payment) say(tr("Оплата пришла после окончания брони ({0}). Деньги возвращены.", location));
        if ((was === "held" || was === "paid") && b.status !== was && (b.status === "cancelled" || b.status === "refunded") && !ownCancels.has(b.id))
          say(tr("Администратор отменил бронь ({0}).{1}", location, was === "paid" ? tr(" Деньги возвращаются.") : ""));
      }
      previous.current = new Map(list.map((b) => [b.id, b.status]));
      setMine(list);
      setMineLoaded(true);
    } catch (err) {
      if (request === mineRequest.current && token === auth.get()?.token && err instanceof ApiError && err.status === 401) setMine([]);
    }
  }, [say]);

  useEffect(() => {
    mineRequest.current++;
    setMine([]);
    setMineLoaded(false);
    previous.current = new Map();
    if (session?.token) setToast(null);
    else {
      const reason = auth.takeReason();
      if (reason) say(reason);
    }
  }, [session?.token, say]);

  const held = mine.filter((b) => b.status === "held");
  usePoll(loadMine, held.length > 0 ? 2000 : 5000, !!user, session?.token);

  const pageClass = route.page === "catalog" ? "catalog-page" : film ? "cinema-page" : "secondary-page";

  return (
    <WalletProvider>
      {winter && <Snowfall />}
      <Header route={route} username={user?.guest ? null : user?.username ?? null} isAdmin={isAdmin} held={held} />
      <main className={pageClass}>
        {autoGuest && guestFailed && <p className="guest-error" role="alert">{tr("Нет связи с сервисом билетов. Пробуем подключиться снова…")}</p>}
        {route.page === "login" || route.page === "register" ? (
          <AuthPage key={route.page} mode={route.page} next={route.next} />
        ) : (route.page === "checkout" || route.page === "pay") && user && route.param ? (
          <CheckoutPage
            key={`${route.param}:${user.id}`}
            paymentStep={route.page === "pay" && !cinemaSite}
            id={route.param}
            info={mine.find((b) => b.id === route.param)}
            windowSeconds={cancelWindow}
            isAdmin={isAdmin}
            onChanged={loadMine}
            say={say}
          />
        ) : route.page === "race" && user ? (
          <RacePage />
        ) : route.page === "my" && user ? (
          <MyBookingsPage items={mine} loaded={mineLoaded} windowSeconds={cancelWindow} isAdmin={isAdmin} onChanged={loadMine} say={say} />
        ) : route.page === "profile" && user ? (
          <ProfilePage user={user} items={mine} loaded={mineLoaded} />
        ) : route.page === "admin" && isAdmin ? (
          <AdminPage
            tab={route.param}
            myId={user.id}
            onReset={loadMine}
          />
        ) : film ? (
          <FilmHall
            key={film.id}
            film={film}
            mine={mine}
            ready={mineLoaded}
            focusSeat={route.seat}
            onSelection={(current, oldId) => {
              mineRequest.current++;
              if (oldId) ownCancels.add(oldId);
              setMine(list => {
                const rest = list.filter(b => b.id !== oldId && b.id !== current?.id);
                return current ? [{
                  ...current, payment_code: undefined, created_at: current.created_at ?? new Date().toISOString(),
                  refunded_payment: false, paid_at: null, cancelled_at: null,
                }, ...rest] : rest;
              });
            }}
            onChanged={loadMine}
            say={say}
          />
        ) : route.page === "catalog" ? <Catalog /> : autoGuest && !guestFailed ? <p className="hall-empty">{tr("Загружаем…")}</p> : null}
      </main>

      <div className="toast-region" aria-live="assertive">
        {toast && (
          <p className="toast" role="alert">
            {toast}
            <button type="button" aria-label={tr("Закрыть")} onClick={() => setToast(null)}>×</button>
          </p>
        )}
      </div>
    </WalletProvider>
  );
}

interface FilmHallProps {
  film: Film;
  mine: MyBooking[];
  ready: boolean;
  focusSeat?: number;
  onSelection: (current: Booking | null, oldId?: string) => void;
  onChanged: () => void;
  say: (text: string) => void;
}

// Only the reservation ID is remembered. The server supplies its ownership, seat and deadline.
function selectionKey(film: number) {
  return `parter.selection.${auth.get()?.user.id}.${film}`;
}

function storedSelection(film: number) {
  try { return sessionStorage.getItem(selectionKey(film)); } catch { return null; }
}

function FilmHall({ film, mine, ready, focusSeat, onSelection, onChanged, say }: FilmHallProps) {
  const [selection, setSelection] = useState(() => storedSelection(film.id));
  const decision = useRef(false);
  const active = useRef(true);
  const current = mine.find(b => b.id === selection && (b.film_id ?? 1) === film.id && b.status === "held");
  const hold = current && secondsLeft(current) > 0 ? current : null;
  const session = useSession();
  useEffect(() => { setSelection(storedSelection(film.id)); }, [film.id, session?.user.id]);
  function remember(id: string | null) {
    try {
      if (id) sessionStorage.setItem(selectionKey(film.id), id);
      else sessionStorage.removeItem(selectionKey(film.id));
    } catch { /* Private tabs may disable storage. */ }
    if (active.current) setSelection(id);
  }
  useEffect(() => {
    // A paid, cancelled or expired booking must never be reused as a pending selection.
    if (ready && selection && !hold && active.current) remember(null);
  }, [selection, ready, hold]);

  const [seats, setSeats] = useState<Seat[] | null>(null);
  const [offline, setOffline] = useState(false);
  const [pending, setPending] = useState<number | null>(null);
  const requestNumber = useRef(0);

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      requestNumber.current++;
    };
  }, []);

  async function loadSeats() {
    const request = ++requestNumber.current;
    try {
      const data = await api.seats(film.id);
      if (request !== requestNumber.current) return;
      setSeats(data);
      setOffline(false);
    } catch {
      if (request === requestNumber.current) setOffline(true);
    }
  }
  usePoll(loadSeats, 2000);

  const marks = useMemo(() => {
    const status = new Map(seats?.map(seat => [seat.id, seat.status]));
    const result = new Map<number, SeatMark>();
    for (const booking of mine) {
      if ((booking.film_id ?? 1) !== film.id) continue;
      const state = status.get(booking.seat_id);
      if (booking.status === "held" && state === "held") result.set(booking.seat_id, "mine-held");
      if (booking.status === "paid" && state === "sold") result.set(booking.seat_id, "mine-paid");
    }
    return result;
  }, [mine, seats, film.id]);

  function proceed() {
    if (!hold || decision.current || !secondsLeft(hold)) return;
    go(`#/checkout/${hold.id}`);
  }

  async function select(seatId: number | null) {
    if (decision.current || (selection && !ready) || (seatId === null && !hold)) return;
    if (seatId && seatId === hold?.seat_id) return;
    if (seatId && marks.has(seatId)) {
      const own = mine.find(b => (b.film_id ?? 1) === film.id && b.seat_id === seatId && b.status === "held");
      go(own ? `#/checkout/${own.id}` : "#/my");
      return;
    }
    decision.current = true;
    setPending(seatId ?? 0);
    let token = auth.get()?.token;
    try {
      if (!token) {
        await auth.guest();
        token = auth.get()?.token;
        if (!active.current || !token) return;
      }
      const booking = seatId === null
        ? await me.release(hold!.id).then(() => null)
        : hold ? await me.reserve(seatId, film.id, hold.id) : await me.reserve(seatId, film.id);
      if (token !== auth.get()?.token) return;
      remember(booking?.id ?? null);
      onSelection(booking, hold?.id);
      if (active.current) {
        setSeats(list => list?.map(s => {
          if (s.id === booking?.seat_id) return { ...s, status: "held" };
          if (s.id === hold?.seat_id) return { ...s, status: "free" };
          return s;
        }) ?? null);
      }
    } catch (err) {
      if (active.current && token === auth.get()?.token) {
        say(seatId === null ? cancelError(err) : `«${film.title}». ${reserveError(err, seatId)}`);
      }
    } finally {
      decision.current = false;
      if (active.current) {
        setPending(null);
        void loadSeats();
      }
      if (token === auth.get()?.token) onChanged();
    }
  }

  return (
    <Hall film={film} seats={seats} marks={marks} pending={pending} offline={offline}
      hold={hold} focusSeat={focusSeat} restoring={!!selection && !ready}
      onSelect={select} onContinue={proceed} />
  );
}
