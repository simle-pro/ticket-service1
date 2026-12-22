import { formatClock, secondsLeft } from "../api";
import { auth, type MyBooking } from "../auth";
import { useTick } from "../hooks";
import type { Route } from "../route";

interface Props {
  route: Route;
  username: string | null;
  isAdmin: boolean;
  held: MyBooking[]; // bookings waiting for payment, for the timer that follows the user everywhere
}

export function Header({ route, username, isAdmin, held }: Props) {
  const current = (page: Route["page"]) => (route.page === page ? "page" : undefined);
  return (
    <header className="top">
      <a className="brand" href="#/">Партер</a>
      <nav aria-label="Разделы">
        <a href="#/" aria-current={current("hall")}>Зал</a>
        {username && <a href="#/my" aria-current={current("my")}>Мои билеты</a>}
        {isAdmin && <a href="#/admin" aria-current={current("admin")}>Админка</a>}
      </nav>
      <div className="top-right">
        {held.length > 0 && <TimerPill held={held} active={route.page === "checkout" ? route.param : null} />}
        {username ? (
          <span className="account">
            <a className="account-name" href="#/profile" aria-current={current("profile")} title="Профиль и история покупок">
              {username}
              {isAdmin && <span className="role-badge">админ</span>}
            </a>
            <button type="button" className="link-btn" onClick={() => auth.logout()}>
              Выйти
            </button>
          </span>
        ) : (
          <span className="account">
            <a className="link-btn" href="#/login" aria-current={current("login")}>Войти</a>
            <a className="btn btn--small btn--primary" href="#/register">Регистрация</a>
          </span>
        )}
      </div>
    </header>
  );
}

function TimerPill({ held, active }: { held: MyBooking[]; active: string | null }) {
  useTick(500);
  const soonest = [...held].sort((a, b) => Date.parse(a.expires_at) - Date.parse(b.expires_at))[0];
  const left = secondsLeft(soonest);
  if (soonest.id === active && held.length === 1) return null; // the checkout page shows the big timer
  return (
    <a
      className={`timer-pill${left <= 60 ? " timer-pill--late" : ""}`}
      href={`#/checkout/${soonest.id}`}
      aria-label={`Место ${soonest.seat_id} ждёт оплаты, осталось ${formatClock(left)}. Перейти к оплате`}
    >
      <span className="timer-pill-seat">{soonest.seat_id}</span>
      <span className="timer-pill-time">{formatClock(left)}</span>
      {held.length > 1 && <span className="timer-pill-more">ещё {held.length - 1}</span>}
    </a>
  );
}
