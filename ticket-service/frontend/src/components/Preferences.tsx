import { tr } from "../i18n";
import { ANDROID_APP } from "../cinema";
import { ChevronDown, Globe2, Snowflake } from "lucide-react";
import { memo, useLayoutEffect, type CSSProperties } from "react";
import { languages, setPreferences, usePreferences, type Language } from "../preferences";

export function DisplayControls() {
  const { lang, winter } = usePreferences();
  return (
    <div className="display-controls">
      <button type="button" className="snow-switch" aria-pressed={winter} aria-label={tr("Зимний режим")}
        title={winter ? tr("Выключить зимний режим") : tr("Включить зимний режим")}
        onClick={() => setPreferences({ winter: !winter })}>
        <Snowflake size={19} aria-hidden="true" />
      </button>
      <label className="language-switch">
        <Globe2 size={16} aria-hidden="true" />
        <span aria-hidden="true">{languages[lang].code}</span><ChevronDown size={13} aria-hidden="true" />
        <select value={lang} aria-label={ANDROID_APP ? tr("Язык приложения") : tr("Язык сайта")} onChange={event => setPreferences({ lang: event.target.value as Language })}>
          {Object.entries(languages).map(([id, language]) =>
            <option key={id} value={id} lang={id}>{language.title}</option>)}
        </select>
      </label>
    </div>
  );
}

// The two app roots subscribe so language changes preserve forms, dialogs and the current hold.
export function useDisplay(payment = false) {
  const { lang, winter } = usePreferences();
  useLayoutEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.classList.toggle("winter", winter);
    document.title = payment ? tr("Оплата билета · Партер") : tr("Партер — бронирование мест в кинотеатре");
  }, [lang, winter, payment]);
  return winter;
}

export const Snowfall = memo(function Snowfall() {
  return (
    <div className="snowfall" aria-hidden="true">
      {Array.from({ length: 66 }, (_, i) => {
        const size = i % 9 === 0 ? 11 + i % 8 : 1.5 + (i * 13 % 7) / 2;
        const style = {
          left: (i * 61.803 % 100) + "%",
          "--y": (i * 43 % 100) + "vh",
          "--drift": (i * 23 % 110 - 55) + "px",
          "--size": size + "px",
          "--alpha": .24 + (i * 41 % 45) / 100,
          animationDuration: (13 + i * 7 % 17) + "s",
          animationDelay: -(i * 7.37 % 30) + "s",
        } as CSSProperties;
        return <i key={i} style={style}>{size > 10 && <Snowflake size={size} strokeWidth={1.6} />}</i>;
      })}
    </div>
  );
});
