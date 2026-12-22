import { useRef, useState, type FormEvent } from "react";
import { api, type Seat } from "../api";
import { usePoll } from "../hooks";
import { resetError, seatsWord } from "../messages";
import { reportText, runSelfTest, type StepResult } from "../selftest";

interface Props {
  onReset: () => void; // the hall changed: forget local bookings
}

const TOKEN_KEY = "partner.team-token";

export function AdminPage({ onReset }: Props) {
  const [token, setToken] = useState(() => sessionStorage.getItem(TOKEN_KEY) ?? "");
  const [seats, setSeats] = useState("100");
  const [hold, setHold] = useState("300");
  const [hall, setHall] = useState<Seat[] | null>(null);
  const [resetBusy, setResetBusy] = useState(false);
  const [resetResult, setResetResult] = useState<{ ok: boolean; text: string } | null>(null);

  const [running, setRunning] = useState(false);
  const [steps, setSteps] = useState<StepResult[]>([]);
  const [run, setRun] = useState<{ started: Date; ms: number } | null>(null);
  const [copied, setCopied] = useState(false);
  const t0 = useRef(0);

  usePoll(async () => setHall(await api.seats()), 3000, !running);

  const rememberToken = () => sessionStorage.setItem(TOKEN_KEY, token.trim());
  const counts = hall && {
    free: hall.filter((s) => s.status === "free").length,
    held: hall.filter((s) => s.status === "held").length,
    sold: hall.filter((s) => s.status === "sold").length,
  };

  async function reset(e: FormEvent) {
    e.preventDefault();
    const n = Number(seats);
    const h = Number(hold);
    setResetBusy(true);
    setResetResult(null);
    try {
      await api.reset(token.trim(), n, h);
      rememberToken();
      setResetResult({ ok: true, text: `Зал сброшен: ${n} ${seatsWord(n)}, на оплату ${h} с. Все брони и платежи удалены.` });
      onReset();
      setHall(await api.seats().catch(() => null));
    } catch (err) {
      setResetResult({ ok: false, text: resetError(err) });
    } finally {
      setResetBusy(false);
    }
  }

  async function startTest() {
    if (!token.trim()) {
      setSteps([]);
      setResetResult({ ok: false, text: "Для теста нужен токен команды." });
      return;
    }
    if (!window.confirm(`Тест удалит все брони и платежи. В конце зал вернётся к ${seats} ${seatsWord(Number(seats))} и брони на ${hold} с. Запустить?`)) return;
    rememberToken();
    setRunning(true);
    setSteps([]);
    setCopied(false);
    const started = new Date();
    t0.current = performance.now();
    setRun({ started, ms: 0 });
    try {
      await runSelfTest({ token: token.trim(), restoreSeats: Number(seats), restoreHold: Number(hold) }, (s) =>
        setSteps((prev) => [...prev, s]),
      );
    } finally {
      setRun({ started, ms: performance.now() - t0.current });
      setRunning(false);
      onReset();
      setHall(await api.seats().catch(() => null));
    }
  }

  const report = run ? reportText(steps, run.started, run.ms) : "";
  const pass = steps.filter((s) => s.verdict === "pass").length;
  const fail = steps.filter((s) => s.verdict === "fail").length;

  return (
    <section className="page page--admin">
      <h1>Админка</h1>
      <p className="lead">Управление залом и проверка всей системы. Действия здесь требуют токен команды.</p>

      <div className="admin-grid">
        <div className="admin-side">
          <label className="field">
            Токен команды
            <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} />
          </label>

          <div className="admin-card">
            <h2>Зал сейчас</h2>
            {counts ? (
              <dl className="stats">
                <div><dt>Свободно</dt><dd>{counts.free}</dd></div>
                <div><dt>Ждут оплаты</dt><dd>{counts.held}</dd></div>
                <div><dt>Продано</dt><dd>{counts.sold}</dd></div>
              </dl>
            ) : (
              <p className="muted">{running ? "Идёт тест…" : "Загружаем…"}</p>
            )}
          </div>

          <form className="admin-card form" onSubmit={reset}>
            <h2>Сброс зала</h2>
            <label>
              Сколько мест
              <input type="number" min={1} max={2147483647} step={1} required value={seats} onChange={(e) => setSeats(e.target.value)} />
            </label>
            <label>
              Время на оплату, секунд
              <input type="number" min={1} max={2147483647} step={1} required value={hold} onChange={(e) => setHold(e.target.value)} />
            </label>
            <button type="submit" className="btn btn--danger" disabled={resetBusy || running || !token.trim()}>
              {resetBusy ? "Сбрасываем…" : "Сбросить зал"}
            </button>
            {resetResult && (
              <p className={resetResult.ok ? "form-ok" : "form-error"} role={resetResult.ok ? "status" : "alert"}>
                {resetResult.text}
              </p>
            )}
          </form>
        </div>

        <div className="admin-card admin-test">
          <div className="test-head">
            <div>
              <h2>Проверка системы</h2>
              <p className="muted">
                Отправляет с этой страницы те же запросы, что автопроверка: брони, гонку за одно место, оплату, webhook без
                токена, истечение брони. Занимает около 10 секунд. Зал сбрасывается, в конце восстанавливается по полям
                «Сброс зала».
              </p>
            </div>
            <button type="button" className="btn btn--primary" onClick={startTest} disabled={running}>
              {running ? "Идёт проверка…" : "Запустить тест"}
            </button>
          </div>

          {run && (
            <div className={`test-summary ${running ? "" : fail ? "test-summary--fail" : "test-summary--pass"}`} role="status">
              <strong>
                {running
                  ? `Выполнено шагов: ${steps.length}`
                  : fail
                    ? `Не прошли ${fail} из ${pass + fail} проверок`
                    : `Все ${pass} проверок прошли`}
              </strong>
              {!running && <span>{(run.ms / 1000).toFixed(1)} с</span>}
              {!running && steps.length > 0 && (
                <span className="test-actions">
                  <button
                    type="button"
                    className="btn btn--small"
                    onClick={() => navigator.clipboard?.writeText(report).then(() => setCopied(true), () => setCopied(false))}
                  >
                    {copied ? "Скопировано" : "Скопировать отчёт"}
                  </button>
                  <a
                    className="btn btn--small"
                    download={`ticket-service-test-${run.started.toISOString().slice(0, 19).replace(/:/g, "-")}.txt`}
                    href={`data:text/plain;charset=utf-8,${encodeURIComponent(report)}`}
                  >
                    Скачать .txt
                  </a>
                </span>
              )}
            </div>
          )}

          <ol className="steps">
            {steps.map((s, i) => (
              <li key={i} className={`step step--${s.verdict}`}>
                <span className="step-mark" aria-label={s.verdict === "pass" ? "прошло" : s.verdict === "fail" ? "не прошло" : "информация"}>
                  {s.verdict === "pass" ? "✓" : s.verdict === "fail" ? "✗" : "i"}
                </span>
                <div className="step-body">
                  <p className="step-title">{s.title}</p>
                  <p className="step-cmp">
                    Ждали <b>{s.expected}</b>, получили <b>{s.got}</b>
                  </p>
                  {s.exchanges.length > 0 && (
                    <details>
                      <summary>{s.exchanges.length === 1 ? "Запрос и ответ" : `Примеры запросов (${s.exchanges.length})`}</summary>
                      {s.exchanges.map((e, j) => (
                        <div className="exchange" key={j}>
                          <code className="exchange-req">
                            {e.method} {e.path}
                            {e.withToken && " + X-Team-Token"}
                          </code>
                          {e.body !== undefined && <pre>{JSON.stringify(e.body, null, 2)}</pre>}
                          <code className={`exchange-status exchange-status--${Math.floor(e.status / 100)}`}>
                            {e.status || "нет ответа"} за {e.ms} мс
                          </code>
                          <pre>{typeof e.response === "string" ? e.response || "(пустое тело)" : JSON.stringify(e.response, null, 2)}</pre>
                        </div>
                      ))}
                    </details>
                  )}
                </div>
              </li>
            ))}
            {running && <li className="step step--running"><span className="step-mark" aria-hidden="true" /><div className="step-body"><p className="step-title">Выполняется…</p></div></li>}
          </ol>
        </div>
      </div>
    </section>
  );
}
