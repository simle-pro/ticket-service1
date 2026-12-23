import { tr } from "../i18n";
import { useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Clock3, Download, Snowflake, Ticket } from "lucide-react";
import { usePreferences } from "../preferences";
import { CINEMA } from "../sites";
import { ANDROID_APP, FILMS, nextShow } from "../cinema";
import { filmHref } from "../route";

export function Catalog() {
  const { winter } = usePreferences();
  const [index, setIndex] = useState(0);
  const touch = useRef<{ x: number; y: number } | null>(null);
  const film = FILMS[index];
  const shift = (step: number) => setIndex(i => (i + step + FILMS.length) % FILMS.length);

  return (
    <>
      <section className="feature billboard" aria-label={tr("Фильмы в прокате")}
        onTouchStart={e => { touch.current = { x: e.touches[0].clientX, y: e.touches[0].clientY }; }}
        onTouchEnd={e => {
          if (!touch.current) return;
          const dx = e.changedTouches[0].clientX - touch.current.x;
          const dy = e.changedTouches[0].clientY - touch.current.y;
          if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.6) shift(dx < 0 ? 1 : -1);
          touch.current = null;
        }}>
        <div key={film.id} className="scenery" aria-hidden="true">
          <img src={film.poster} alt="" fetchPriority="high" />
          {film.id === 1 && <span className="sunlight" />}
        </div>
        <div className="cinema-width billboard-content">
          <div key={film.id} className="film-copy" aria-live="polite">
            {winter && <div className="holiday-greeting"><Snowflake size={17} aria-hidden="true" />{tr("С Новым годом!")}</div>}
            <div className="film-bits"><span>{film.age}</span>2026<i />{film.genre}<i />{film.duration}</div>
            <h1>{film.title}</h1>
            <p>{film.description}</p>
            <div className="film-actions">
              <a href={filmHref(film.id)} className="action-hot"><Ticket size={21} />{tr("Выбрать место")}</a>
              <span>{tr("{0} в {1}", nextShow(undefined, film.time).day, film.time)}</span>
            </div>
          </div>
          <div className="billboard-nav">
            <div className="film-indicators">
              {FILMS.map((item, i) => <button type="button" key={item.id} aria-label={tr("Показать «{0}»", item.title)}
                aria-pressed={i === index} onClick={() => setIndex(i)} />)}
            </div>
            <button type="button" onClick={() => shift(-1)} aria-label={tr("Предыдущий фильм")}><ChevronLeft /></button>
            <button type="button" onClick={() => shift(1)} aria-label={tr("Следующий фильм")}><ChevronRight /></button>
          </div>
        </div>
      </section>
      <section className="cinema-width repertoire" aria-labelledby="now-showing">
        <div className="repertoire-heading">
          <h2 id="now-showing">{tr("Сейчас в кино")}</h2>
          {!ANDROID_APP && <a className="apk-download" href={CINEMA + "Parter.apk"} download="Parter.apk">
            <Download size={17} aria-hidden="true" />{tr("Скачать APK")}
          </a>}
        </div>
        <div className="film-grid">
          {FILMS.map(item => {
            const show = nextShow(undefined, item.time);
            return (
              <a className="movie" key={item.id} href={filmHref(item.id)} aria-label={tr("{0}, {1} в {2}. Выбрать место", item.title, show.day.toLowerCase(), item.time)}>
                <div className="movie-art">
                  <img src={item.poster} alt="" />
                  <span className="age">{item.age}</span>
                  <span className="movie-time"><Clock3 size={15} />{show.day} · {item.time}</span>
                </div>
                <h3>{item.title}</h3>
                <p>{item.genre} <span>·</span> {item.duration}</p>
              </a>
            );
          })}
        </div>
      </section>
    </>
  );
}
