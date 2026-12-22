import { Clock3, LogOut, MapPin, Settings2, Ticket, UserRound } from "lucide-react";
import { formatClock, secondsLeft } from "../api";
import { auth, type MyBooking } from "../auth";
import { useTick } from "../hooks";
import { getFilm } from "../cinema";
import { filmHref, loginHref, type Route } from "../route";

interface Props {
  route: Route;
  username: string | null;
  isAdmin: boolean;
  held: MyBooking[];
  selected?: number | null;
}

export function Header({ route, username, isAdmin, held, selected }: Props) {
  const current = (page: Route["page"]) => (route.page === page ? "page" : undefined);
  const signIn = route.page === "hall" ? loginHref(filmHref(Number(route.param), selected)) : "#/login";
  return (
    <header className="cinema-header">
      <div className="cinema-width header-inner">
        <a className="wordmark" href="#/" aria-label="Партер, главная">
          <img src="/favicon.svg" alt="" width="38" height="34" />Партер
        </a>
        <nav aria-label="Разделы">
          <a className="hall-link" href="#/" aria-current={current("hall") ?? current("catalog")}>Афиша</a>
          <a href={username ? "#/my" : loginHref("#/my")} aria-label="Мои билеты" aria-current={current("my")}>
            <Ticket size={21} /><span>Мои билеты</span>
          </a>
          {isAdmin && <a href="#/admin" aria-label="Управление" aria-current={current("admin")}>
            <Settings2 size={21} /><span>Управление</span>
          </a>}
        </nav>
        <div className="member-side">
          <span className="cinema-city"><MapPin size={17} />Душанбе</span>
          {held.length > 0 && <TimerPill held={held} active={route.page === "checkout" ? route.param : null} />}
          <a className="member-btn" href={username ? "#/profile" : signIn} aria-current={current(username ? "profile" : "login")}
            aria-label={username ? `Профиль ${username}` : "Войти"}>
            <UserRound size={18} /><span>{username ?? "Войти"}</span>
          </a>
          {username && <button className="signout" type="button" aria-label="Выйти" title="Выйти" onClick={() => auth.logout()}><LogOut size={19} /></button>}
        </div>
      </div>
    </header>
  );
}

function TimerPill({ held, active }: { held: MyBooking[]; active: string | null }) {
  useTick(500);
  const soonest = held.reduce((a, b) => Date.parse(a.expires_at) < Date.parse(b.expires_at) ? a : b);
  const left = secondsLeft(soonest);
  if (soonest.id === active && held.length === 1) return null;
  return (
    <a className="hold-clock" href={`#/checkout/${soonest.id}`} aria-label={`До конца брони ${formatClock(left)}. Открыть бронь «${getFilm(soonest.film_id).title}»`}>
      <Clock3 size={16} />{formatClock(left)}
    </a>
  );
}
