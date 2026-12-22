import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type Seat } from "./api";
import { auth, me, ownCancels, useSession, type MyBooking } from "./auth";
import { seatLabel } from "./cinema";
import { AdminPage } from "./components/admin/AdminPage";
import { AuthPage } from "./components/AuthPage";
import { CheckoutPage } from "./components/CheckoutPage";
import { Hall, type SeatMark } from "./components/Hall";
import { Header } from "./components/Header";
import { MyBookingsPage } from "./components/MyBookingsPage";
import { ProfilePage } from "./components/ProfilePage";
import { usePoll } from "./hooks";
import { reserveError } from "./messages";
import { go, loginHref, useRoute } from "./route";

export function App() {
  const route = useRoute();
  const session = useSession();
  const user = session?.user ?? null;
  const isAdmin = user?.role === "admin";

  const [seats, setSeats] = useState<Seat[] | null>(null);
  const [seatsDown, setSeatsDown] = useState(false);
  const [mine, setMine] = useState<MyBooking[]>([]);
  const [mineLoaded, setMineLoaded] = useState(false);
  const [cancelWindow, setCancelWindow] = useState(1200);
  const [selected, setSelected] = useState<number | null>(null);
  const [pendingSeat, setPendingSeat] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const previous = useRef(new Map<string, string>());

  const say = useCallback((text: string) => {
    setToast(text);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 6000);
  }, []);

  // Pages that need an account or the admin role.
  useEffect(() => {
    if (!user && (route.page === "my" || route.page === "profile" || route.page === "admin" || route.page === "checkout")) {
      go(loginHref(window.location.hash || "#/"));
    } else if (user && !isAdmin && route.page === "admin") {
      go("#/");
    } else if (user && (route.page === "login" || route.page === "register")) {
      go(route.next && route.next.startsWith("#/") ? route.next : "#/");
    }
  }, [user, isAdmin, route.page, route.next]);

  // A role change or a block by an admin reaches this tab within half a minute.
  usePoll(() => auth.refresh(), 30_000, !!user);

  const loadSeats = useCallback(async () => {
    try {
      setSeats(await api.seats());
      setSeatsDown(false);
    } catch {
      setSeatsDown(true);
    }
  }, []);
  usePoll(loadSeats, 2000, route.page === "hall");

  const loadMine = useCallback(async () => {
    if (!auth.get()) return;
    try {
      const { bookings: list, cancel_window_seconds } = await me.bookings();
      setCancelWindow(cancel_window_seconds);
      // tell about changes that happened while the user was elsewhere
      for (const b of list) {
        const was = previous.current.get(b.id);
        if (was === "held" && b.status === "paid") say(`Билет оплачен. ${seatLabel(b.seat_id)}.`);
        if (was === "held" && b.status === "expired") say(`Время брони вышло. ${seatLabel(b.seat_id)} снова свободно.`);
        if (was === "held" && b.status === "refunded" && !b.refunded_payment) say(`Оплата пришла после окончания брони (${seatLabel(b.seat_id)}). Деньги возвращены.`);
        // cancelled by an admin (own cancels already got their message)
        if ((was === "held" || was === "paid") && b.status !== was && (b.status === "cancelled" || b.status === "refunded") && !ownCancels.has(b.id))
          say(`Администратор отменил бронь (${seatLabel(b.seat_id)}).${was === "paid" ? " Деньги возвращаются." : ""}`);
      }
      previous.current = new Map(list.map((b) => [b.id, b.status]));
      setMine(list);
      setMineLoaded(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setMine([]);
    }
  }, [say]);

  useEffect(() => {
    setMine([]);
    setMineLoaded(false);
    previous.current = new Map();
    if (session?.token) setToast(null);
    else {
      // signed out by the server (blocked, expired): say why, wherever the user is
      const reason = auth.takeReason();
      if (reason) say(reason);
    }
  }, [session?.token, say]);

  const held = mine.filter((b) => b.status === "held");
  usePoll(loadMine, held.length > 0 ? 2000 : 5000, !!user);

  const marks = useMemo(() => {
    const m = new Map<number, SeatMark>();
    for (const b of mine) {
      if (b.status === "held") m.set(b.seat_id, "mine-held");
      else if (b.status === "paid" && !m.has(b.seat_id)) m.set(b.seat_id, "mine-paid");
    }
    if (seats) {
      const status = new Map(seats.map((s) => [s.id, s.status]));
      for (const [id, mark] of m) {
        const now = status.get(id);
        if (now === undefined || (mark === "mine-held" && now !== "held") || (mark === "mine-paid" && now !== "sold")) m.delete(id);
      }
    }
    return m;
  }, [mine, seats]);

  async function pick(seatId: number) {
    if (!user) {
      go(loginHref("#/"));
      return;
    }
    if (marks.get(seatId) === "mine-paid") {
      go("#/my");
      return;
    }
    const own = held.find((b) => b.seat_id === seatId);
    if (own) {
      go(`#/checkout/${own.id}`);
      return;
    }
    setPendingSeat(seatId);
    try {
      const b = await me.reserve(seatId);
      setSelected(null);
      void loadMine();
      go(`#/checkout/${b.id}`);
    } catch (err) {
      say(reserveError(err, seatId));
      void loadSeats();
    } finally {
      setPendingSeat(null);
    }
  }

  return (
    <>
      <Header route={route} username={user?.username ?? null} isAdmin={isAdmin} held={held} />
      <main className={route.page === "hall" ? "cinema-page" : "secondary-page"}>
        {route.page === "login" || route.page === "register" ? (
          <AuthPage key={route.page} mode={route.page} next={route.next} />
        ) : route.page === "checkout" && user && route.param ? (
          <CheckoutPage
            key={route.param}
            id={route.param}
            info={mine.find((b) => b.id === route.param)}
            windowSeconds={cancelWindow}
            isAdmin={isAdmin}
            onChanged={loadMine}
            say={say}
          />
        ) : route.page === "my" && user ? (
          <MyBookingsPage items={mine} loaded={mineLoaded} windowSeconds={cancelWindow} isAdmin={isAdmin} onChanged={loadMine} say={say} />
        ) : route.page === "profile" && user ? (
          <ProfilePage user={user} items={mine} loaded={mineLoaded} />
        ) : route.page === "admin" && isAdmin ? (
          <AdminPage
            tab={route.param}
            myId={user.id}
            onReset={() => {
              setSeats(null);
              void loadMine();
            }}
          />
        ) : (
          <Hall seats={seats} marks={marks} pending={pendingSeat} onPick={pick} offline={seatsDown}
            selected={selected} onSelect={setSelected} loggedIn={!!user} />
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
