import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Seat } from "./api";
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
import { reserveError } from "./messages";
import { go, loginHref, useRoute } from "./route";

export function App() {
  const route = useRoute();
  const session = useSession();
  const user = session?.user ?? null;
  const isAdmin = !ANDROID_APP && user?.role === "admin";

  const film = route.page === "hall" ? getFilm(Number(route.param)) : null;
  const [guestFailed, setGuestFailed] = useState(false);
  const [mine, setMine] = useState<MyBooking[]>([]);
  const [mineLoaded, setMineLoaded] = useState(false);
  const [cancelWindow, setCancelWindow] = useState(1200);
  const [choice, setChoice] = useState<{ filmId: number; seat: number | null } | null>(null);
  const selected = film && choice?.filmId === film.id ? choice.seat : route.seat ?? null;
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const previous = useRef(new Map<string, string>());
  const mineRequest = useRef(0);

  const say = useCallback((text: string) => {
    setToast(text);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 6000);
  }, []);

  useEffect(() => setChoice(null), [route.page, route.param, route.seat]);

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
        if (was === "held" && b.status === "paid") say(`Билет оплачен. ${location}.`);
        if (was === "held" && b.status === "expired") say(`Время брони вышло. ${location}.`);
        if (was === "held" && b.status === "refunded" && !b.refunded_payment) say(`Оплата пришла после окончания брони (${location}). Деньги возвращены.`);
        if ((was === "held" || was === "paid") && b.status !== was && (b.status === "cancelled" || b.status === "refunded") && !ownCancels.has(b.id))
          say(`Администратор отменил бронь (${location}).${was === "paid" ? " Деньги возвращаются." : ""}`);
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
      <Header route={route} username={user?.guest ? null : user?.username ?? null} isAdmin={isAdmin} held={held} />
      <main className={pageClass}>
        {autoGuest && guestFailed && <p className="guest-error" role="alert">Нет связи с сервисом билетов. Пробуем подключиться снова…</p>}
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
            selected={selected}
            onSelect={seat => setChoice({ filmId: film.id, seat })}
            onChanged={loadMine}
            say={say}
          />
        ) : route.page === "catalog" ? <Catalog /> : autoGuest && !guestFailed ? <p className="hall-empty">Загружаем…</p> : null}
      </main>

      <div className="toast-region" aria-live="assertive">
        {toast && (
          <p className="toast" role="alert">
            {toast}
            <button type="button" aria-label="Закрыть" onClick={() => setToast(null)}>×</button>
          </p>
        )}
      </div>
    </WalletProvider>
  );
}

interface FilmHallProps {
  film: Film;
  mine: MyBooking[];
  selected: number | null;
  onSelect: (seat: number | null) => void;
  onChanged: () => void;
  say: (text: string) => void;
}

function FilmHall({ film, mine, selected, onSelect, onChanged, say }: FilmHallProps) {
  const [seats, setSeats] = useState<Seat[] | null>(null);
  const [offline, setOffline] = useState(false);
  const [pending, setPending] = useState<number | null>(null);
  const requestNumber = useRef(0);
  const active = useRef(true);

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

  async function pick(seatId: number) {
    if (marks.has(seatId)) {
      const own = mine.find(b => (b.film_id ?? 1) === film.id && b.seat_id === seatId && b.status === "held");
      go(own ? `#/checkout/${own.id}` : "#/my");
      return;
    }
    if (pending !== null) return;
    setPending(seatId);
    let token = auth.get()?.token;
    try {
      if (!token) {
        await auth.guest();
        token = auth.get()?.token;
        if (!active.current || !token) return;
      }
      const booking = await me.reserve(seatId, film.id);
      if (token !== auth.get()?.token) return;
      onChanged();
      if (active.current) go(`#/checkout/${booking.id}`);
    } catch (err) {
      if (active.current && token === auth.get()?.token) {
        say(`«${film.title}». ${reserveError(err, seatId)}`);
        void loadSeats();
      }
    } finally {
      if (active.current) setPending(null);
    }
  }

  return (
    <Hall film={film} seats={seats} marks={marks} pending={pending} onPick={pick} offline={offline}
      selected={selected} onSelect={onSelect} />
  );
}
