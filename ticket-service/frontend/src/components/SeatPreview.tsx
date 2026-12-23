import { tr } from "../i18n";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { HoldClock } from "./Reservation";
import type { Seat, Booking } from "../api";
import { seatLabel } from "../cinema";
import { goToSeats } from "./Showtime";

const Auditorium3D = lazy(() => import("./Auditorium3D"));

interface Props {
  poster: string;
  hall: number;
  seats: Seat[];
  selected: number | null;
  hold: Booking | null;
  locked: boolean;
  onClose: () => void;
  onSelect: (id: number) => void;
}

export function SeatPreview({ poster, hall, seats, selected, hold, locked, onClose, onSelect }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [preview, setPreview] = useState(selected);
  const active = seats.find(seat => seat.id === preview && seat.status === "free");

  useEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    return () => modal.close();
  }, []);

  function apply() {
    if (!active || locked) return;
    if (active.id !== selected) onSelect(active.id);
    onClose();
    requestAnimationFrame(goToSeats);
  }

  return (
    <dialog ref={dialog} className="cinema-preview" aria-label={tr("Зал {0} в 3D", hall)} onCancel={onClose}
      onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="scene-slot">
        <button type="button" className="scene-close" aria-label={tr("Закрыть 3D-зал")} onClick={onClose}><X size={21} /></button>
        <Suspense fallback={<p className="scene-wait">{tr("Загружаем 3D-зал…")}</p>}>
          <Auditorium3D seats={seats} selected={active?.id ?? null} onSelect={setPreview} onPick={id => {
            if (locked) return;
            setPreview(id);
            if (id !== selected) onSelect(id);
          }} poster={poster} />
        </Suspense>
      </div>
      <div className="scene-confirm">
        <strong aria-live="polite">{active ? seatLabel(active.id) : preview ? tr("Это место уже занято") : tr("Выберите кресло")}</strong>
        {hold && <HoldClock hold={hold} />}
        <button type="button" className="action-hot" disabled={!active || locked} onClick={apply}>{selected && active?.id === selected ? tr("К билету") : tr("Выбрать место")}</button>
      </div>
    </dialog>
  );
}
