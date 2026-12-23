import { tr, translateDetail } from "../../i18n";
import { locale } from "../../preferences";
import { useState, type ReactNode } from "react";
import { ApiError } from "../../api";
import { usePoll } from "../../hooks";

/** Loads rows every few seconds and shows them with a filter and a refresh time. */
export function useAdminRows<T>(load: () => Promise<T[]>, everyMs = 4000) {
  const [rows, setRows] = useState<T[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [at, setAt] = useState<Date | null>(null);
  const [round, setRound] = useState(0);
  usePoll(async () => {
    try {
      setRows(await load());
      setError(null);
      setAt(new Date());
    } catch (err) {
      setError(err instanceof ApiError ? (err.status === 0 ? tr("Нет связи с сервером") : translateDetail(err.detail)) : tr("Не удалось загрузить"));
    }
  }, everyMs, true, round);
  return { rows, error, at, reload: () => setRound((n) => n + 1) };
}

export function TableShell({
  rows,
  error,
  at,
  empty,
  toolbar,
  note,
  children,
}: {
  rows: unknown[] | null;
  error: string | null;
  at: Date | null;
  empty: string;
  toolbar?: ReactNode;
  note?: string | null;
  children: ReactNode;
}) {
  return (
    <div className="admin-card admin-table-card">
      <div className="table-toolbar">
        {toolbar}
        <span className="muted table-updated">
          {error ? <span className="form-error">{error}</span> : at ? tr("Обновлено в {0}", at.toLocaleTimeString(locale())) : tr("Загружаем…")}
        </span>
      </div>
      {note && <p className="table-note" role="status">{note}</p>}
      {rows && rows.length === 0 ? <p className="muted">{empty}</p> : <div className="table-scroll">{children}</div>}
    </div>
  );
}
