import { useEffect, useRef, useState } from "react";
import { Eye } from "lucide-react";
import { ANDROID_APP, PRICE, type Film } from "../cinema";
import type { Seat } from "../api";
import { Reservation } from "./Reservation";
import { Legend, SeatMap, type SeatMark } from "./SeatMap";
import { SeatPreview } from "./SeatPreview";
import { Showtime } from "./Showtime";

export type { SeatMark } from "./SeatMap";

interface Props {
  film: Film;
  seats: Seat[] | null;
  marks: Map<number, SeatMark>;
  pending: number | null;
  onPick: (id: number) => void;
  selected: number | null;
  onSelect: (id: number | null) => void;
  offline: boolean;
  loggedIn: boolean;
}

export function Hall({ film, seats, marks, pending, onPick, selected, onSelect, offline, loggedIn }: Props) {
  const [preview, setPreview] = useState(false);
  const [lost, setLost] = useState(false);
  const resume = useRef(selected !== null);
  const locked = pending !== null;
  const available = seats?.filter(seat => seat.status === "free").length;
  const canPreview = seats && seats.length > 0 && seats.length <= 150 && !locked;
  const choice = seats?.find(seat => seat.id === selected && seat.status === "free")?.id ?? null;

  useEffect(() => {
    if (!resume.current || !seats) return;
    resume.current = false;
    document.getElementById("choose-seat")?.scrollIntoView();
  }, [seats]);

  useEffect(() => {
    if (seats && selected && !choice && !locked) {
      onSelect(null);
      setLost(true);
    }
  }, [seats, selected, choice, locked, onSelect]);

  function select(id: number | null) {
    setLost(false);
    onSelect(id);
  }

  function choose(id: number) {
    if (marks.has(id)) onPick(id);
    else select(id === selected ? null : id);
  }

  const openView = canPreview ? () => setPreview(true) : null;

  return (
    <>
      <Showtime film={film} openPreview={openView} />
      <section className="cinema-width choose-seat" id="choose-seat" aria-labelledby="seat-heading">
        <div className="plan">
          <div className="plan-head">
            <div className="map-title">
              <h2 id="seat-heading">Выбор места</h2>
              {choice && openView
                ? <button className="seat-view" type="button" onClick={openView}><Eye size={17} />Вид с места</button>
                : <span>{PRICE}</span>}
            </div>
            <Legend owned={marks.size > 0} />
          </div>
          {offline && <p className="map-alert" role="alert">{ANDROID_APP ? "Нет связи с залом. Подключите телефон к той же сети Wi-Fi, что и Mac. Пробуем снова…" : "Потеряна связь с залом. Обновляем данные…"}</p>}
          {lost && <p className="map-alert" role="status">Это кресло уже заняли. Выберите другое.</p>}
          {available === 0 && !!seats?.length && <p className="map-alert" role="status">Свободных мест на этот сеанс нет.</p>}
          {seats ? <SeatMap seats={seats} marks={marks} selected={choice} locked={locked} choose={choose} />
            : !offline && <p className="map-message" role="status">Загружаем схему зала…</p>}
          {!!seats?.length && <p className="map-total">Свободно {available} из {seats.length}</p>}
        </div>
        <Reservation film={film} openView={openView} selected={choice} pending={locked} offline={offline} loggedIn={loggedIn}
          clear={() => select(null)} reserve={() => { if (choice) onPick(choice); }} />
      </section>
      {preview && canPreview && <SeatPreview hall={film.hall} poster={film.poster} seats={seats} selected={choice} onClose={() => setPreview(false)} onSelect={select} />}
    </>
  );
}
