import { useState } from "react";
import { seatLabel } from "../cinema";
import { me } from "../auth";
import { cancelDone, cancelError } from "../messages";

interface Props {
  id: string;
  seatId: number;
  paid: boolean;
  label?: string;
  className?: string;
  onDone: (message: string) => void;
  onError: (message: string) => void;
}

export function CancelButton({ id, seatId, paid, label, className = "btn btn--danger btn--small", onDone, onError }: Props) {
  const [busy, setBusy] = useState(false);
  async function run() {
    const location = seatLabel(seatId).toLowerCase();
    const question = paid
      ? `Вернуть билет (${location})? Деньги вернутся, место станет свободным.`
      : `Отменить бронь (${location})? Место станет свободным.`;
    if (!window.confirm(question)) return;
    setBusy(true);
    try {
      onDone(cancelDone(await me.cancel(id), seatId));
    } catch (err) {
      onError(cancelError(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <button type="button" className={className} onClick={run} disabled={busy}>
      {busy ? "Отменяем…" : (label ?? (paid ? "Вернуть билет" : "Отменить бронь"))}
    </button>
  );
}
