import { Box, CalendarDays, Clock3, DoorOpen, Ticket } from "lucide-react";
import { memo, useRef, type PointerEvent } from "react";
import { FILM, POSTER, SHOW_TIME, nextShow } from "../cinema";

function Embers() {
  return Array.from({ length: 22 }, (_, i) => (
    <i key={i} style={{ left: `${33 + (i * 29 % 64)}%`, bottom: `${7 + (i * 43 % 48)}%`,
      animationDelay: `-${i * 0.91}s`, animationDuration: `${6 + i % 8}s` }} />
  ));
}

const Scenery = memo(function Scenery() {
  return <div aria-hidden="true" className="scenery">
    <img src={POSTER} alt="" fetchPriority="high" />
    <span className="sunlight" />
    <Embers />
  </div>;
});

export function goToSeats() {
  document.getElementById("choose-seat")?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
}

export function Showtime({ openPreview }: { openPreview: (() => void) | null }) {
  const hero = useRef<HTMLElement>(null);
  const show = nextShow();

  function move(event: PointerEvent) {
    if (event.pointerType !== "mouse" || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    hero.current?.style.setProperty("--drift", `${(event.clientX / window.innerWidth - .5) * 14}px`);
  }

  return (
    <section className="feature" ref={hero} onPointerMove={move} onPointerLeave={() => hero.current?.style.setProperty("--drift", "0px")}>
      <Scenery />
      <div className="cinema-width film-copy">
        <div className="film-bits"><span>16+</span>2026<i />Фантастика<i />2 ч 18 мин</div>
        <h1>{FILM}</h1>
        <div className="show-details">
          <span><CalendarDays />{show.day}, {show.date}</span>
          <span><Clock3 />{SHOW_TIME}</span>
          <span><DoorOpen />Зал 1</span>
        </div>
        <div className="film-actions">
          <button type="button" className="action-hot" onClick={goToSeats}><Ticket size={21} />Выбрать место</button>
          {openPreview && <button type="button" className="action-glass" onClick={openPreview}><Box size={21} />Зал в 3D</button>}
        </div>
      </div>
    </section>
  );
}
