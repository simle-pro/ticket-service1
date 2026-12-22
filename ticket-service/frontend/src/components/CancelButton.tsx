import { useState } from "react";
import { me } from "../auth";
import { cancelDone, cancelError } from "../messages";

interface Props {
  id: string;
  seatId: number;
  paid: boolean; // a paid ticket: the money is returned
  label?: string;
  className?: string;
  onDone: (message: string) => void;
  onError: (message: string) => void;
}

/** Cancels a booking after one confirmation. Used by the buyer and by the admin. */
export function CancelButton({ id, seatId, paid, label, className = "btn btn--danger btn--small", onDone, onError }: Props) {
  const [busy, setBusy] = useState(false);
  async function run() {
    const question = paid
      ? `Вернуть билет на место ${seatId}? Деньги вернутся, место станет свободным.`
      : `Отменить бронь места ${seatId}? Место станет свободным.`;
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
