import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ChevronLeft, ChevronRight, Eye, Move, RotateCcw } from "lucide-react";
import type { Seat } from "../api";
import { placeNumber, rowNumber, seatLabel as label } from "../cinema";
import { createCinema } from "./cinemaScene";
import "./auditorium3d.css";

type Props = {
  seats: Seat[];
  selected: number | null;
  onSelect: (id: number) => void;
  poster: string;
};

const status = { free: "Свободно", held: "Забронировано", sold: "Продано" };

function FlatHall({ seats, selected, onSelect, poster }: Props) {
  const rows = Math.ceil(Math.max(0, ...seats.map(seat => seat.id)) / 10);
  return (
    <div className="aud-flat">
      <div className="aud-flat-screen"><img src={poster} alt="" /></div>
      <p>3D недоступно. Выберите место на схеме.</p>
      <div className="aud-flat-map">
        {Array.from({ length: rows }, (_, i) => <span key={i} style={{ gridRow: i + 1, gridColumn: 1 }}>{i + 1}</span>)}
        {seats.map(seat => {
          const place = placeNumber(seat.id);
          return (
            <button type="button" key={seat.id} disabled={seat.status !== "free"}
              aria-label={label(seat.id) + ", " + status[seat.status]} aria-pressed={seat.id === selected}
              style={{ gridRow: rowNumber(seat.id), gridColumn: place + (place > 5 ? 2 : 1) }}
              onClick={() => onSelect(seat.id)}>{place}</button>
          );
        })}
      </div>
    </div>
  );
}

export default function Auditorium3D({ seats, selected, onSelect, poster }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const marker = useRef<HTMLDivElement>(null);
  const scene = useRef<ReturnType<typeof createCinema> | null>(null);
  const choose = useRef(onSelect);
  const [hover, setHover] = useState<number | null>(null);
  const [inside, setInside] = useState(selected !== null);
  const [flat, setFlat] = useState(false);
  const free = seats.filter(seat => seat.status === "free");
  const current = free.find(seat => seat.id === selected)?.id ?? null;
  const view = inside && current !== null;
  const pointed = seats.find(seat => seat.id === (hover ?? current));
  const signature = seats.map(seat => seat.id).join(",");

  useEffect(() => { choose.current = onSelect; }, [onSelect]);
  useEffect(() => { if (!current) setInside(false); }, [current]);
  useEffect(() => {
    if (!host.current || !marker.current || !signature || flat) return;
    try {
      scene.current = createCinema(host.current, marker.current, poster, { seats, selected: current, inside: view }, {
        pick: id => choose.current(id),
        hover: setHover,
        lost: () => setFlat(true),
      });
    } catch {
      setFlat(true);
    }
    return () => {
      scene.current?.dispose();
      scene.current = null;
    };
  }, [signature, poster, flat]);

  useEffect(() => {
    scene.current?.update({ seats, selected: current, inside: view });
  }, [seats, current, view]);

  function step(direction: number) {
    if (!free.length) return;
    const index = free.findIndex(seat => seat.id === current);
    const start = index < 0 && direction < 0 ? 0 : index;
    onSelect(free[(start + free.length + direction) % free.length].id);
  }

  if (!seats.length) return <div className="aud-no-seats">В зале пока нет мест.</div>;
  if (flat) return <FlatHall seats={seats} selected={current} onSelect={onSelect} poster={poster} />;

  return (
    <div className="aud-3d" role="group" aria-label="Интерактивный кинозал"
      onKeyDown={event => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        step(event.key === "ArrowLeft" ? -1 : 1);
      }}>
      <div className="aud-canvas" ref={host} />
      <div className="aud-menu">
        {view ? (
          <button type="button" onClick={() => setInside(false)}><ArrowLeft /> Обзор зала</button>
        ) : (
          <div className="aud-legend">
            <span>Свободно</span><span>Занято</span>
          </div>
        )}
        <button type="button" aria-label="Вернуть камеру в центр" title="Вернуть камеру в центр"
          onClick={() => scene.current?.reset()}><RotateCcw /></button>
      </div>
      <div className="aud-marker" ref={marker} hidden>
        {pointed && <>{label(pointed.id)}{pointed.status !== "free" && <small>{status[pointed.status]}</small>}</>}
      </div>
      <div className="aud-bottom">
        {current === null && <div className="aud-help"><Move /> Поверните зал или нажмите на кресло</div>}
        <div className="aud-controls">
          <button type="button" title="Предыдущее свободное место" aria-label="Предыдущее свободное место"
            disabled={free.length < 2} onClick={() => step(-1)}><ChevronLeft /></button>
          {view && current !== null ? <span aria-live="polite">{label(current)}</span> :
            <button className="aud-look" type="button" disabled={!free.length} onClick={() => {
              if (current === null && free.length) onSelect(free[Math.floor((free.length - 1) / 2)].id);
              setInside(true);
            }}>
              <Eye /> {free.length ? "Вид с места" : "Нет свободных мест"}
            </button>}
          <button type="button" title="Следующее свободное место" aria-label="Следующее свободное место"
            disabled={free.length < 2} onClick={() => step(1)}><ChevronRight /></button>
        </div>
      </div>
    </div>
  );
}
