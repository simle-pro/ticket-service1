import { ArrowRight, Eye, EyeOff, LockKeyhole, UserRound } from "lucide-react";
import { getFilm } from "../cinema";
import { useState, type FormEvent } from "react";
import { ApiError } from "../api";
import { auth } from "../auth";
import { go, parseRoute } from "../route";

interface Props {
  mode: "login" | "register";
  next: string | null;
}

export function AuthPage({ mode, next }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(() => auth.takeReason());
  const isLogin = mode === "login";
  const target = next && next.startsWith("#/") ? next : "#/";
  const destination = parseRoute(target);
  const film = getFilm(destination.page === "hall" ? Number(destination.param) : null);
  const other = `#/${isLogin ? "register" : "login"}${next ? `?next=${encodeURIComponent(next)}` : ""}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (isLogin) await auth.login(username.trim(), password);
      else await auth.register(username.trim(), password);
      go(target);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.status === 0
            ? "Нет связи с сервером. Попробуйте ещё раз."
            : err.status === 422
              ? "Логин: от 3 до 32 латинских букв, цифр, точек, дефисов или подчёркиваний. Пароль: не короче 8 символов."
              : err.detail
          : "Не получилось. Попробуйте ещё раз.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="auth-page">
      <div className="poster-panel" aria-hidden="true">
        <img src={film.poster} alt="" />
        <div className="poster-caption">
          <span>Сейчас в кино</span>
          <strong>{film.title}</strong>
        </div>
      </div>
      <div className="auth-content">
        <h1>{isLogin ? "Вход" : "Регистрация"}</h1>
        <p className="lead">
          {isLogin
            ? next ? "Войдите, чтобы продолжить покупку." : "Войдите, чтобы открыть свои билеты и брони."
            : "Создайте аккаунт, чтобы покупать и хранить билеты."}
        </p>
        <form className="form" onSubmit={submit}>
          <div className="auth-field">
            <label htmlFor="username">Логин</label>
            <div className="input-wrap">
              <UserRound aria-hidden="true" size={18} />
              <input
                id="username"
                autoComplete="username"
                autoCapitalize="none"
                placeholder={isLogin ? "Ваш логин" : "Придумайте логин"}
                required
                minLength={isLogin ? 1 : 3}
                maxLength={32}
                pattern={isLogin ? undefined : "[A-Za-z0-9_.\\-]+"}
                title={isLogin ? undefined : "Латинские буквы, цифры, точка, дефис, подчёркивание"}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
            </div>
            {!isLogin && <span className="hint">3–32 символа. Латиница, цифры, точка, дефис или подчёркивание.</span>}
          </div>
          <div className="auth-field">
            <label htmlFor="password">Пароль</label>
            <div className="input-wrap">
              <LockKeyhole aria-hidden="true" size={18} />
              <input
                id="password"
                type={visible ? "text" : "password"}
                placeholder={isLogin ? "Ваш пароль" : "Минимум 8 символов"}
                autoComplete={isLogin ? "current-password" : "new-password"}
                required
                minLength={isLogin ? 1 : 8}
                maxLength={128}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? "Скрыть пароль" : "Показать пароль"}>
                {visible ? <EyeOff size={19} /> : <Eye size={19} />}
              </button>
            </div>
          </div>
          {error && <p className="form-error" role="alert">{error}</p>}
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? "Подождите…" : isLogin ? "Войти" : "Зарегистрироваться"}
            {!busy && <ArrowRight size={18} aria-hidden="true" />}
          </button>
        </form>
        <p className="auth-switch">
          {isLogin ? "Нет аккаунта? " : "Уже есть аккаунт? "}
          <a href={other}>{isLogin ? "Зарегистрироваться" : "Войти"}</a>
        </p>
      </div>
    </section>
  );
}
