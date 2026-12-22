import { useState, type FormEvent } from "react";
import { ApiError } from "../api";
import { auth } from "../auth";
import { go } from "../route";

interface Props {
  mode: "login" | "register";
  next: string | null;
}

export function AuthPage({ mode, next }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(() => auth.takeReason());
  const isLogin = mode === "login";
  const target = next && next.startsWith("#/") ? next : "#/";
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
    <section className="page page--narrow auth-page">
      <h1>{isLogin ? "Вход" : "Регистрация"}</h1>
      <p className="lead">
        {next ? "Чтобы купить билет, войдите в аккаунт." : isLogin ? "Войдите, чтобы покупать билеты и видеть свои брони." : "Аккаунт нужен, чтобы покупать билеты и видеть их на любом устройстве."}
      </p>
      <form className="form" onSubmit={submit}>
        <label>
          Логин
          <input
            autoComplete="username"
            required
            minLength={isLogin ? 1 : 3}
            maxLength={32}
            pattern={isLogin ? undefined : "[A-Za-z0-9_.\\-]+"}
            title={isLogin ? undefined : "Латинские буквы, цифры, точка, дефис, подчёркивание"}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>
        <label>
          Пароль
          <input
            type="password"
            autoComplete={isLogin ? "current-password" : "new-password"}
            required
            minLength={isLogin ? 1 : 8}
            maxLength={128}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {!isLogin && <span className="hint">Не короче 8 символов.</span>}
        </label>
        <button type="submit" className="btn btn--primary" disabled={busy}>
          {busy ? "Подождите…" : isLogin ? "Войти" : "Зарегистрироваться"}
        </button>
        {error && <p className="form-error" role="alert">{error}</p>}
      </form>
      <p className="auth-switch">
        {isLogin ? "Нет аккаунта? " : "Уже есть аккаунт? "}
        <a href={other}>{isLogin ? "Зарегистрируйтесь" : "Войдите"}</a>
      </p>
    </section>
  );
}
