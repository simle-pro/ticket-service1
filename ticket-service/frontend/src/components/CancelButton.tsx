import { tr } from "../i18n";
import { useState } from "react";
import { preferences } from "../preferences";
import { ANDROID_APP, getFilm, seatLabel } from "../cinema";
import { me } from "../auth";
import { cancelDone, cancelError } from "../messages";

interface Props {
  id: string;
  filmId?: number;
  seatId: number;
  paid: boolean;
  label?: string;
  className?: string;
  onDone: (message: string) => void;
  onError: (message: string) => void;
}

export function CancelButton({ id, filmId, seatId, paid, label, className = "btn btn--danger btn--small", onDone, onError }: Props) {
  const [busy, setBusy] = useState(false);
  async function run() {
    const film = getFilm(filmId);
    const location = `«${film.title}», ${seatLabel(seatId).toLowerCase()}`;
    const question = paid
      ? tr("Вернуть билет ({0})? Деньги вернутся, место станет свободным.", location)
      : tr("Отменить бронь ({0})? Место станет свободным.", location);
    if (!window.confirm(ANDROID_APP ? `[${preferences().lang}] ${question}` : question)) return;
    setBusy(true);
    try {
      onDone(`«${film.title}». ${cancelDone(await me.cancel(id), seatId)}`);
    } catch (err) {
      onError(cancelError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <button type="button" className={className} onClick={run} disabled={busy}>
      {busy ? tr("Отменяем…") : (label ?? (paid ? tr("Вернуть билет") : tr("Отменить бронь")))}
    </button>
  );
}
