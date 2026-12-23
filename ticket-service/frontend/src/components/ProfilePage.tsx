import { tr, translateDetail } from "../i18n";
import { History, KeyRound } from "lucide-react";
import { ANDROID_APP, cinemaDate, cinemaTime, getFilm, placeNumber, rowNumber } from "../cinema";
import { useState, type FormEvent } from "react";
import { ApiError } from "../api";
import { me, type MyBooking, type User } from "../auth";
import { STATUS_LABEL } from "../messages";
import { filmHref } from "../route";

interface Props {
  user: User;
  items: MyBooking[];
  loaded: boolean;
}

const dateTime = (t: string | null) =>
  t ? cinemaDate(t) + ", " + cinemaTime(t) : null;

function story(b: MyBooking): string[] {
  const lines = [tr("Забронировано {0}", dateTime(b.created_at))];
  if (b.paid_at) lines.push(tr("Оплачено {0}", dateTime(b.paid_at)));
  if (b.cancelled_at) lines.push(`${b.refunded_payment ? tr("Билет возвращён") : tr("Бронь отменена")} ${dateTime(b.cancelled_at)}`);
  if (b.status === "refunded") lines.push(tr("Деньги вернулись на карту"));
  else if (b.status === "cancelled" && b.refunded_payment) lines.push(tr("Деньги возвращаются"));
  if (b.status === "expired") lines.push(tr("Не оплачено вовремя, место освобождено"));
  return lines;
}

export function ProfilePage({ user, items, loaded }: Props) {
  const bought = items.filter((b) => b.status === "paid").length;
  const returned = items.filter((b) => b.refunded_payment || b.status === "refunded").length;
  const cancelled = items.filter((b) => b.status === "cancelled" || b.status === "expired").length - items.filter((b) => b.status === "cancelled" && b.refunded_payment).length;
  return (
    <section className="page profile">
      <h1>{tr("Профиль")}</h1>
      <div className="profile-card">
        <div className="profile-identity">
          <span className="avatar" aria-hidden="true">{user.guest ? tr("Г") : user.username.charAt(0).toUpperCase()}</span>
          <div>
            <p className="profile-name">
              {user.guest ? tr("Гость") : user.username}
              <span className={`role-badge${user.role === "admin" ? "" : " role-badge--buyer"}`}>{user.role === "admin" ? tr("админ") : tr("покупатель")}</span>
            </p>
            {user.guest ? <p className="muted">{ANDROID_APP ? tr("Билеты и чеки доступны в этом приложении.") : tr("Билеты и чеки доступны в этом браузере.")}</p> : user.created_at && <p className="muted">{tr("С нами с")} {cinemaDate(user.created_at, true)}</p>}
          </div>
        </div>
        <dl className="profile-stats">
          <div><dt>{tr("Билетов сейчас")}</dt><dd>{bought}</dd></div>
          <div><dt>{tr("Возвратов")}</dt><dd>{returned}</dd></div>
          <div><dt>{tr("Отмен и просрочек")}</dt><dd>{Math.max(0, cancelled)}</dd></div>
        </dl>
      </div>

      <div className="profile-history">
        <h2><History size={20} aria-hidden="true" /> {tr("История покупок")}</h2>
        {!loaded ? (
          <p className="muted">{tr("Загружаем…")}</p>
        ) : items.length === 0 ? (
          <p className="muted">
            {tr("Пока пусто.")} <a href="#/">{tr("Выберите фильм")}</a>{tr(", и покупка появится здесь.")}
          </p>
        ) : (
          <ol className="history">
            {items.map((b) => {
              const film = getFilm(b.film_id);
              return (
                <li key={b.id} className={`history-item history-item--${b.status}`}>
                  <span className="history-seat">
                    <small>{tr("Ряд {0}", rowNumber(b.seat_id))}</small>
                    <strong>{placeNumber(b.seat_id)}</strong>
                    <small>{tr("место")}</small>
                  </span>
                  <div className="history-body">
                    <a className="link-btn" href={filmHref(film.id)}>{film.title} · {tr("Зал {0}", film.hall)}</a>{" "}
                    <span className={`badge badge--${b.status}`}>{STATUS_LABEL[b.status]}</span>
                    <ul className="history-steps">
                      {story(b).map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  </div>
                  <span className="history-actions">
                    {(b.status === "held" || b.status === "paid") && <a className="link-btn" href={`#/checkout/${b.id}`}>{b.status === "paid" ? tr("Открыть чек") : tr("Открыть")}</a>}
                    <code title={b.id}>{b.id.slice(0, 8)}</code>
                  </span>
                </li>
              );
            })}
          </ol>
        )}
        <p className="muted history-note">{tr("Брони, удалённые при сбросе зала администратором, из истории пропадают.")}</p>
      </div>
      {user.guest ? <aside className="profile-password form">
        <h2>{tr("Гостевой режим")}</h2>
        <p className="muted">{ANDROID_APP ? tr("Карта и история привязаны к приложению. Если удалить приложение или очистить его данные, доступ к ним пропадёт.")
          : tr("Карта и история привязаны к этому браузеру. Если очистить данные сайта, доступ к ним пропадёт.")}</p>
        <a className="btn" href="#/login">{tr("Войти в другой аккаунт")}</a>
      </aside> : <PasswordForm />}
    </section>
  );
}

function PasswordForm() {
  const [oldPassword, setOld] = useState("");
  const [newPassword, setNew] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setNote(null);
    try {
      await me.changePassword(oldPassword, newPassword);
      setOld("");
      setNew("");
      setNote({ ok: true, text: tr("Пароль изменён. Входите с новым паролем.") });
    } catch (err) {
      setNote({
        ok: false,
        text:
          err instanceof ApiError
            ? err.status === 422
              ? tr("Новый пароль должен быть не короче 8 символов.")
              : err.status === 0
                ? tr("Нет связи с сервером.")
                : translateDetail(err.detail)
            : tr("Не получилось сменить пароль."),
      });
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="form profile-password" onSubmit={submit}>
      <h2><KeyRound size={20} aria-hidden="true" /> {tr("Сменить пароль")}</h2>
      <label>
        {tr("Текущий пароль")}
        <input type="password" autoComplete="current-password" required maxLength={128} value={oldPassword} onChange={(e) => setOld(e.target.value)} />
      </label>
      <label>
        {tr("Новый пароль")}
        <input type="password" autoComplete="new-password" required minLength={8} maxLength={128} value={newPassword} onChange={(e) => setNew(e.target.value)} />
        <span className="hint">{tr("Не короче 8 символов.")}</span>
      </label>
      <button type="submit" className="btn btn--primary" disabled={busy}>
        {busy ? tr("Сохраняем…") : tr("Сменить пароль")}
      </button>
      {note && (
        <p className={note.ok ? "form-ok" : "form-error"} role={note.ok ? "status" : "alert"}>
          {note.text}
        </p>
      )}
    </form>
  );
}
