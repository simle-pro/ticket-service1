import { FILMS, getFilm } from "../../cinema";
import { Activity, Armchair, FlaskConical, RotateCcw } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { admin, auth, type Overview } from "../../auth";
import { usePoll } from "../../hooks";
import { resetError, seatsWord } from "../../messages";
import { reportText, runSelfTest, type StepResult } from "../../selftest";

export function AdminOverview({ onReset }: { onReset: () => void }) {
  const [seats, setSeats] = useState("100");
  const [hold, setHold] = useState("300");
  const [filmId, setFilmId] = useState(1);
  const [ov, setOv] = useState<Overview | null>(null);
  const [resetBusy, setResetBusy] = useState(false);
  const [resetResult, setResetResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [running, setRunning] = useState(false);
  const [steps, setSteps] = useState<StepResult[]>([]);
  const [run, setRun] = useState<{ started: Date; ms: number } | null>(null);
  const [copied, setCopied] = useState(false);
  const t0 = useRef(0);

  const lastRequest = useRef(0);
  usePoll(async () => {
    const request = ++lastRequest.current;
    const result = await admin.overview(filmId);
    if (request === lastRequest.current) setOv(result);
  }, 3000, !running && !resetBusy, filmId);

  async function reset(e: FormEvent) {
    e.preventDefault();
    const n = Number(seats);
    const h = Number(hold);
    lastRequest.current++;
    setResetBusy(true);
    setResetResult(null);
    try {
      await admin.reset(n, h);
      setResetResult({ ok: true, text: `Во всех залах по ${n} ${seatsWord(n)}, на оплату ${h} с. Все брони и платежи удалены.` });
      onReset();
      setOv(null);
    } catch (err) {
      setResetResult({ ok: false, text: resetError(err) });
    } finally {
      setResetBusy(false);
    }
  }

  async function startTest() {
    const session = auth.get();
    if (!session) return;
    if (!window.confirm(`Тест удалит брони и платежи всех фильмов. В конце в каждом зале будет ${seats} ${seatsWord(Number(seats))}, на оплату ${hold} с. Запустить?`)) return;
    lastRequest.current++;
    setRunning(true);
    setSteps([]);
    setCopied(false);
    const started = new Date();
    t0.current = performance.now();
    setRun({ started, ms: 0 });
    try {
      await runSelfTest({ authToken: session.token, restoreSeats: Number(seats), restoreHold: Number(hold) }, (s) =>
        setSteps((prev) => [...prev, s]),
      );
    } finally {
      setRun({ started, ms: performance.now() - t0.current });
      setRunning(false);
      onReset();
      setOv(null);
    }
  }

  const report = run ? reportText(steps, run.started, run.ms) : "";
  const pass = steps.filter((s) => s.verdict === "pass").length;
  const fail = steps.filter((s) => s.verdict === "fail").length;

  return (
    <div className="admin-grid">
      <div className="admin-side">
        <div className="admin-card">
          <h2><Armchair size={20} aria-hidden="true" /> Зал {getFilm(filmId).hall}</h2>
          <select
            className="table-search"
            aria-label="Фильм для обзора зала"
            value={filmId}
            disabled={running || resetBusy}
            onChange={event => {
              lastRequest.current++;
              setOv(null);
              setFilmId(Number(event.target.value));
            }}
          >
            {FILMS.map(film => <option key={film.id} value={film.id}>{film.title}</option>)}
          </select>
          {ov && ov.seats.total > 0 && (
            <div className="occupancy" aria-hidden="true">
              <span style={{ flex: ov.seats.free }} />
              <span style={{ flex: ov.seats.held }} />
              <span style={{ flex: ov.seats.sold }} />
            </div>
          )}
          {ov ? (
            <dl className="stats">
              <div><dt>Свободно</dt><dd>{ov.seats.free}</dd></div>
              <div><dt>Ждут оплаты</dt><dd>{ov.seats.held}</dd></div>
              <div><dt>Продано</dt><dd>{ov.seats.sold}</dd></div>
              <div><dt>Аккаунтов</dt><dd>{ov.users.total}</dd></div>
              <div><dt>Админов</dt><dd>{ov.users.admins}</dd></div>
              <div><dt>Мест всего</dt><dd>{ov.seats.total}</dd></div>
            </dl>
          ) : (
            <p className="muted">{running ? "Идёт тест…" : "Загружаем…"}</p>
          )}
        </div>

        <form className="admin-card form" onSubmit={reset}>
          <h2><RotateCcw size={19} aria-hidden="true" /> Сброс всех залов</h2>
          <p className="reset-warning">Сброс удалит брони и платежи всех фильмов.</p>
          <label>
            Мест в каждом зале
            <input type="number" min={1} max={2147483647} step={1} required value={seats} onChange={(e) => setSeats(e.target.value)} />
          </label>
          <label>
            Время на оплату, секунд
            <input type="number" min={1} max={2147483647} step={1} required value={hold} onChange={(e) => setHold(e.target.value)} />
          </label>
          <button type="submit" className="btn btn--danger" disabled={resetBusy || running}>
            {resetBusy ? "Сбрасываем…" : "Сбросить все залы"}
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
            <h2><Activity size={20} aria-hidden="true" /> Проверка системы</h2>
            <p className="muted">Тест удалит брони и платежи всех фильмов. В конце каждый зал получит параметры из формы сброса.</p>
          </div>
          <button type="button" className="btn btn--primary" onClick={startTest} disabled={running || resetBusy}>
            {running ? "Идёт проверка…" : "Запустить тест"}
          </button>
        </div>

        {!run && (
          <div className="test-preview">
            <FlaskConical size={36} strokeWidth={1.4} aria-hidden="true" />
            <strong>Результаты появятся здесь</strong>
            <p>Проверим доступ, одновременные брони, оплату, webhook и освобождение мест.</p>
          </div>
        )}
        {run && (
          <div className={`test-summary ${running ? "" : fail ? "test-summary--fail" : "test-summary--pass"}`} role="status">
            <strong>
              {running ? `Выполнено шагов: ${steps.length}` : fail ? `Не прошли ${fail} из ${pass + fail} проверок` : `Все ${pass} проверок прошли`}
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
                          {e.withAuth && " + вход админа"}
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
          {running && (
            <li className="step step--running">
              <span className="step-mark" aria-hidden="true" />
              <div className="step-body"><p className="step-title">Выполняется…</p></div>
            </li>
          )}
        </ol>
      </div>
    </div>
  );
}
