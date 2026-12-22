import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import type { Seat } from "../api";
import { POSTER, seatLabel } from "../cinema";
import { goToSeats } from "./Showtime";

const Auditorium3D = lazy(() => import("./Auditorium3D"));

interface Props {
  seats: Seat[];
  selected: number | null;
  onClose: () => void;
  onSelect: (id: number) => void;
}

export function SeatPreview({ seats, selected, onClose, onSelect }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [preview, setPreview] = useState(selected);
  const active = seats.find(seat => seat.id === preview && seat.status === "free");

  useEffect(() => {
    const modal = dialog.current!;
    modal.showModal();
    return () => modal.close();
  }, []);

  function apply() {
    if (!active) return;
    onSelect(active.id);
    onClose();
    requestAnimationFrame(goToSeats);
  }

  return (
    <dialog ref={dialog} className="cinema-preview" aria-label="Зал 1 в 3D" onCancel={onClose}
      onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
      <div className="scene-slot">
        <button type="button" className="scene-close" aria-label="Закрыть 3D-зал" onClick={onClose}><X size={21} /></button>
        <Suspense fallback={<p className="scene-wait">Загружаем 3D-зал…</p>}>
          <Auditorium3D seats={seats} selected={active?.id ?? null} onSelect={setPreview} poster={POSTER} />
        </Suspense>
      </div>
      <div className="scene-confirm">
        <strong aria-live="polite">{active ? seatLabel(active.id) : preview ? "Это место уже занято" : "Выберите кресло"}</strong>
        <button type="button" className="action-hot" disabled={!active} onClick={apply}>Выбрать место</button>
      </div>
    </dialog>
  );
}
