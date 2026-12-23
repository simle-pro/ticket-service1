import { tr } from "../i18n";
import { ArrowLeft, CheckCircle2, CircleAlert, Play, RotateCw } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError, type RaceResult } from "../api";
import { me } from "../auth";

const BUYERS = 300;
const COOLDOWN_MS = 10_000;

export function passed(result: RaceResult) {
  const delays = result.delays_ms;
  return result.attempts === BUYERS && result.seat_id === 1 && result.seat_sold === true &&
    result.reserved === 1 && result.paid === 1 && result.debits === 1 && result.conflicts === BUYERS - 1 &&
    result.errors === 0 && Number.isInteger(result.duration_ms) && result.duration_ms > 0 &&
    Array.isArray(delays) && delays.length === BUYERS && new Set(delays).size === BUYERS &&
    delays.every(ms => Number.isSafeInteger(ms) && ms > 0) &&
    result.winner !== null && result.winner === result.first_arrival &&
    result.winner === delays.indexOf(Math.min(...delays)) + 1;
}

function RaceButton({ busy, until, repeat, run }: { busy: boolean; until: number; repeat: boolean; run: () => void }) {
  const [now, setNow] = useState(() => performance.now());
  const left = Math.max(0, Math.ceil((until - now) / 1000));
  useEffect(() => {
    if (!until) return;
    const tick = () => {
      const current = performance.now();
      setNow(current);
      if (current >= until) window.clearInterval(id);
    };
    const id = window.setInterval(tick, 250);
    tick();
    return () => window.clearInterval(id);
  }, [until]);

  return <button type="button" className="btn btn--primary" disabled={busy || left > 0} aria-busy={busy} onClick={run}>
    {repeat || busy ? <RotateCw size={18} /> : <Play size={18} />}
    {busy ? tr("Идёт проверка…") : left > 0 ? tr("Повтор через {0} с", left) : repeat ? tr("Проверить снова") : tr("Запустить проверку")}
  </button>;
}

export function RacePage() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<RaceResult | null>(null);
  const [until, setUntil] = useState(0);
  const [error, setError] = useState<"busy" | "failed" | null>(null);

  async function run() {
    if (busy || performance.now() < until) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const outcome = await me.race();
      setResult(outcome);
      setUntil(performance.now() + Math.max(0, COOLDOWN_MS - outcome.duration_ms));
    } catch (err) {
      const blocked = err instanceof ApiError && err.status === 429;
      if (blocked) setUntil(performance.now() + COOLDOWN_MS);
      setError(blocked ? "busy" : "failed");
    } finally {
      setBusy(false);
    }
  }

  const ok = result !== null && passed(result);
  const leaders = ok ? result.delays_ms.map((ms, index) => ({ ms, id: index + 1 }))
    .sort((a, b) => a.ms - b.ms).slice(0, 2) : [];
  return (
    <section className="page race-page">
      <a className="back-link" href="#/"><ArrowLeft size={17} /> {tr("К афише")}</a>
      <h1>{tr("300 покупателей, одно место")}</h1>
      <p className="lead">{tr("Все стартуют одновременно. Моделируем разную задержку сети. Билет получает тот, чей запрос пришёл первым.")}</p>
      <div className="race-panel">
        <div className="race-view">
          <div className="race-dots" aria-hidden="true" data-busy={busy} data-complete={ok}>
            {Array.from({ length: BUYERS }, (_, i) => <i key={i} data-winner={ok && result.winner === i + 1} />)}
          </div>
          <div className="race-key">
            <span>{tr("300 участников")}</span>
            {ok && <span>{tr("Победитель № {0}", result.winner)}</span>}
          </div>
          {ok && <div className="race-arrivals">
            {leaders.map(({ id, ms }, i) => <div key={id}>
              <span>{i === 0 ? tr("Первый запрос") : tr("Второй запрос")}</span>
              <strong>№ {id} · {ms} {tr("мс")}</strong>
            </div>)}
          </div>}
        </div>
        <div className="race-report">
          <div className="race-status" aria-live="polite">
            {busy ? <h2>{tr("Проверяем бронирование…")}</h2> : result ? <>
              <h2 className={ok ? "race-ok" : "race-issue"}>
                {ok ? <CheckCircle2 /> : <CircleAlert />}{ok ? tr("Продан один билет") : tr("Проверка не пройдена")}
              </h2>
              <dl>
                <div><dt>{tr("Попыток")}</dt><dd>{result.attempts}</dd></div>
                <div><dt>{tr("Успешных броней")}</dt><dd>{result.reserved}</dd></div>
                <div><dt>{tr("Демо-оплат")}</dt><dd>{result.paid}</dd></div>
                <div><dt>{tr("Списаний с тестовых карт")}</dt><dd>{result.debits}</dd></div>
                <div><dt>{tr("Место уже занято")}</dt><dd>{result.conflicts}</dd></div>
                <div><dt>{tr("Ошибок")}</dt><dd>{result.errors}</dd></div>
                <div><dt>{tr("Время проверки")}</dt><dd>{result.duration_ms} {tr("мс")}</dd></div>
              </dl>
            </> : <>
              <h2>{tr("Проверка бронирования")}</h2>
              <p className="muted">{tr("Ожидаем одну успешную покупку. Остальные 299 покупателей должны получить ответ «Место занято».")}</p>
            </>}
          </div>
          <RaceButton busy={busy} until={until} repeat={!!result || !!error} run={run} />
          {error && <p className="form-error" role="alert">{error === "busy"
            ? tr("Проверка уже идёт или только что закончилась. Подождите немного и попробуйте снова.")
            : tr("Не удалось получить результат. Повторите проверку.")}</p>}
          <p className="hint">{tr("Тестовый зал · Кресло № 1. Ваш баланс и места на афише не изменятся.")}</p>
        </div>
      </div>
    </section>
  );
}
