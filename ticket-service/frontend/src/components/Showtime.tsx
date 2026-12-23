import { tr } from "../i18n";
import { ArrowLeft, Box, CalendarDays, Clock3, DoorOpen, Ticket } from "lucide-react";
import { memo, useRef, type PointerEvent } from "react";
import { nextShow, type Film } from "../cinema";

function Embers() {
  return Array.from({ length: 22 }, (_, i) => (
    <i key={i} style={{ left: `${33 + (i * 29 % 64)}%`, bottom: `${7 + (i * 43 % 48)}%`,
      animationDelay: `-${i * 0.91}s`, animationDuration: `${6 + i % 8}s` }} />
  ));
}

const Scenery = memo(function Scenery({ poster }: { poster: string }) {
  return <div aria-hidden="true" className="scenery">
    <img src={poster} alt="" fetchPriority="high" />
    <span className="sunlight" />
    <Embers />
  </div>;
});

export function goToSeats() {
  document.getElementById("choose-seat")?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
}

export function Showtime({ film, openPreview }: { film: Film; openPreview: (() => void) | null }) {
  const hero = useRef<HTMLElement>(null);
  const show = nextShow(undefined, film.time);

  function move(event: PointerEvent) {
    if (event.pointerType !== "mouse" || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    hero.current?.style.setProperty("--drift", `${(event.clientX / window.innerWidth - .5) * 14}px`);
  }

  return (
    <section className="feature" ref={hero} onPointerMove={move} onPointerLeave={() => hero.current?.style.setProperty("--drift", "0px")}>
      <Scenery poster={film.poster} />
      <div className="cinema-width film-copy">
        <a href="#/" className="all-films"><ArrowLeft size={16} aria-hidden="true" /> {tr("Все фильмы")}</a>
        <div className="film-bits"><span>{film.age}</span>2026<i />{film.genre}<i />{film.duration}</div>
        <h1>{film.title}</h1>
        <div className="show-details">
          <span><CalendarDays />{show.day}, {show.date}</span>
          <span><Clock3 />{film.time}</span>
          <span><DoorOpen />{tr("Зал {0}", film.hall)}</span>
        </div>
        <div className="film-actions">
          <button type="button" className="action-hot" onClick={goToSeats}><Ticket size={21} />{tr("Выбрать место")}</button>
          {openPreview && <button type="button" className="action-glass" onClick={openPreview}><Box size={21} />{tr("Зал в 3D")}</button>}
        </div>
      </div>
    </section>
  );
}
