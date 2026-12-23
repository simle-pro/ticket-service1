import { tr } from "../i18n";
import { ArrowLeft, CheckCircle2, CircleAlert, Play, RotateCw } from "lucide-react";
import { useState } from "react";
import { ApiError, type RaceResult } from "../api";
import { me } from "../auth";

export function passed(result: RaceResult) {
  return result.attempts === 300 && result.reserved === 1 && result.paid === 1 && result.conflicts === 299 &&
    result.errors === 0 && result.winner !== null && result.winner >= 1 && result.winner <= result.attempts;
}

export function RacePage() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<RaceResult | null>(null);
  const [error, setError] = useState<"busy" | "failed" | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await me.race());
    } catch (err) {
      setError(err instanceof ApiError && err.status === 429 ? "busy" : "failed");
    } finally {
      setBusy(false);
    }
  }

  const ok = result && passed(result);
  return (
    <section className="page race-page">
      <a className="back-link" href="#/"><ArrowLeft size={17} /> {tr("К афише")}</a>
      <h1>{tr("300 покупателей, одно место")}</h1>
      <p className="lead">{tr("Все 300 покупателей одновременно пытаются купить билет на одно кресло. Проверка проходит в отдельном зале. Места на афише и баланс карты не изменятся.")}</p>
      <div className="race-panel">
        <div className="race-view">
          <div className="race-dots" aria-hidden="true" data-busy={busy} data-complete={!!ok && !busy}>
            {Array.from({ length: 300 }, (_, i) => <i key={i} data-winner={!busy && result?.winner === i + 1} />)}
          </div>
          <div className="race-key">
            <span>{tr("300 участников")}</span>
            {result?.winner && !busy && <span>{tr("Победитель № {0}", result.winner)}</span>}
          </div>
        </div>
        <div className="race-report" aria-live="polite">
          {busy ? <h2>{tr("Проверяем бронирование…")}</h2> : result ? <>
            <h2 className={ok ? "race-ok" : "race-issue"}>
              {ok ? <CheckCircle2 /> : <CircleAlert />}{ok ? tr("Продан один билет") : tr("Проверка не пройдена")}
            </h2>
            <dl>
              <div><dt>{tr("Попыток")}</dt><dd>{result.attempts}</dd></div>
              <div><dt>{tr("Успешных броней")}</dt><dd>{result.reserved}</dd></div>
              <div><dt>{tr("Демо-оплат")}</dt><dd>{result.paid}</dd></div>
              <div><dt>{tr("Место уже занято")}</dt><dd>{result.conflicts}</dd></div>
              <div><dt>{tr("Ошибок")}</dt><dd>{result.errors}</dd></div>
              <div><dt>{tr("Время проверки")}</dt><dd>{result.duration_ms} {tr("мс")}</dd></div>
            </dl>
          </> : <>
            <h2>{tr("Проверка бронирования")}</h2>
            <p className="muted">{tr("Ожидаем одну успешную покупку. Остальные 299 покупателей должны получить ответ «Место занято».")}</p>
          </>}
          <button type="button" className="btn btn--primary" disabled={busy} onClick={run}>
            {result || busy ? <RotateCw size={18} /> : <Play size={18} />}
            {busy ? tr("Идёт проверка…") : result ? tr("Проверить снова") : tr("Запустить проверку")}
          </button>
          {error && <p className="form-error" role="alert">{error === "busy"
            ? tr("Проверка уже идёт или только что закончилась. Подождите немного и попробуйте снова.")
            : tr("Не удалось получить результат. Повторите проверку.")}</p>}
        </div>
      </div>
    </section>
  );
}
