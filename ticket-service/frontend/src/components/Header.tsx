import { tr } from "../i18n";
import { Clock3, LogOut, Settings2, Ticket, UserRound, UsersRound } from "lucide-react";
import { formatClock } from "../api";
import { auth, type MyBooking } from "../auth";
import { useSecondsLeft } from "../hooks";
import { DisplayControls } from "./Preferences";
import { WalletButton } from "./Wallet";
import { getFilm } from "../cinema";
import { type Route } from "../route";

interface Props {
  route: Route;
  username: string | null;
  isAdmin: boolean;
  held: MyBooking[];
}

export function Header({ route, username, isAdmin, held }: Props) {
  const current = (page: Route["page"]) => (route.page === page ? "page" : undefined);
  // A countdown for another film looks like a new hold before the viewer has picked a seat.
  const displayed = route.page === "hall"
    ? held.find(b => (b.film_id ?? 1) === Number(route.param))
    : held.reduce<MyBooking | undefined>((a, b) => !a || Date.parse(b.expires_at) < Date.parse(a.expires_at) ? b : a, undefined);
  return (
    <header className="cinema-header">
      <div className="cinema-width header-inner">
        <a className="wordmark" href="#/" aria-label={tr("Партер, главная")}>
          <img src="/favicon.svg" alt="" width="38" height="34" />{tr("Партер")}
        </a>
        <nav aria-label={tr("Разделы")}>
          <a className="hall-link" href="#/" aria-current={current("hall") ?? current("catalog")}>{tr("Афиша")}</a>
          <a href="#/my" aria-label={tr("Мои билеты")} aria-current={current("my")}>
            <Ticket size={21} /><span>{tr("Мои билеты")}</span>
          </a>
          <a className="race-link" href="#/race" aria-label={tr("Проверка брони для 300 покупателей")} aria-current={current("race")}>
            <UsersRound size={20} /><span>{tr("Проверка")}</span> 300
          </a>
          {isAdmin && <a href="#/admin" aria-label={tr("Управление")} aria-current={current("admin")}>
            <Settings2 size={21} /><span>{tr("Управление")}</span>
          </a>}
        </nav>
        <div className="member-side">
          <DisplayControls />
          <WalletButton />
          {displayed && route.page !== "checkout" && route.page !== "pay" && <TimerPill hold={displayed} />}
          {username && <a className="member-btn" href="#/profile" aria-current={current("profile")}
            aria-label={tr("Профиль {0}", username)}>
            <UserRound size={18} /><span>{username}</span>
          </a>}
          {username && <button className="signout" type="button" aria-label={tr("Выйти")} title={tr("Выйти")} onClick={() => auth.logout()}><LogOut size={19} /></button>}
        </div>
      </div>
    </header>
  );
}

function TimerPill({ hold }: { hold: MyBooking }) {
  const left = useSecondsLeft(hold);
  if (!left) return null;
  return (
    <a className="hold-clock" href={`#/checkout/${hold.id}`} aria-label={tr("До конца брони {0}. Открыть бронь «{1}»", formatClock(left), getFilm(hold.film_id).title)}>
      <Clock3 size={16} />{formatClock(left)}
    </a>
  );
}
