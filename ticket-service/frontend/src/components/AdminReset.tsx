import { useState, type FormEvent } from "react";
import { api } from "../api";
import { resetError, seatsWord } from "../messages";

interface Props {
  onDone: () => void;
}

const TOKEN_KEY = "partner.team-token";

export function AdminReset({ onDone }: Props) {
  const [seats, setSeats] = useState("100");
  const [hold, setHold] = useState("300");
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) ?? "");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const n = Number(seats);
    const h = Number(hold);
    setBusy(true);
    setResult(null);
    try {
      await api.reset(token.trim(), n, h);
      sessionStorage.setItem(TOKEN_KEY, token.trim());
      setResult({ ok: true, text: `Зал сброшен: ${n} ${seatsWord(n)}, на оплату ${h} с. Все брони и платежи удалены.` });
      onDone();
    } catch (err) {
      setResult({ ok: false, text: resetError(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="page page--narrow">
      <h1>Сброс зала</h1>
      <p className="lead">
        Для демонстрации и тестов. Удаляет все брони и платежи и создаёт зал заново. Нужен токен команды.
      </p>
      <form className="form" onSubmit={submit}>
        <label>
          Сколько мест
          <input type="number" min={1} max={2147483647} step={1} required value={seats} onChange={(e) => setSeats(e.target.value)} />
        </label>
        <label>
          Время на оплату, секунд
          <input type="number" min={1} max={2147483647} step={1} required value={hold} onChange={(e) => setHold(e.target.value)} />
        </label>
        <label>
          Токен команды
          <input type="password" autoComplete="off" required value={token} onChange={(e) => setToken(e.target.value)} />
        </label>
        <button type="submit" className="btn btn--danger" disabled={busy}>
          {busy ? "Сбрасываем…" : "Сбросить зал"}
        </button>
        {result && (
          <p className={result.ok ? "form-ok" : "form-error"} role={result.ok ? "status" : "alert"}>
            {result.text}
          </p>
        )}
      </form>
    </section>
  );
}
