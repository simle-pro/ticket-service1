import { useSyncExternalStore } from "react";

export const languages = {
  ru: { title: "Русский", code: "RU", locale: "ru-RU" },
  tg: { title: "Тоҷикӣ", code: "TJ", locale: "tg-TJ" },
  en: { title: "English", code: "EN", locale: "en-GB" },
};
export type Language = keyof typeof languages;
type Preferences = { lang: Language; winter: boolean };
const storageKey = "parter.preferences.v1";

function validLanguage(value: unknown): value is Language {
  return value === "ru" || value === "tg" || value === "en";
}

function load(): Preferences {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? "null");
    if (validLanguage(saved?.lang) && typeof saved.winter === "boolean") {
      return { lang: saved.lang, winter: saved.winter };
    }
  } catch { /* Use defaults when storage is unavailable. */ }
  return { lang: "ru", winter: true };
}

let current = load();
const subscribers = new Set<() => void>();
const subscribe = (notify: () => void) => {
  subscribers.add(notify);
  return () => { subscribers.delete(notify); };
};
export const preferences = () => current;
export const usePreferences = () => useSyncExternalStore(subscribe, preferences);
export const locale = () => languages[current.lang].locale;

function update(next: Preferences) {
  current = next;
  subscribers.forEach(notify => notify());
}
export function setPreferences(change: Partial<Preferences>) {
  const next = { ...current, ...change };
  try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* Keep in memory. */ }
  update(next);
}

window.addEventListener("storage", event => {
  if (event.key === storageKey) update(load());
});

// Each host has its own storage. Only pass the two display options in the fragment.
export function withPreferences(hash: string) {
  const [path, query] = hash.split("?");
  const params = new URLSearchParams(query);
  params.set("lang", current.lang);
  params.set("winter", current.winter ? "1" : "0");
  return path + "?" + params;
}

export function readPreferenceHash() {
  const [path, query] = location.hash.split("?");
  const params = new URLSearchParams(query);
  if (!params.has("lang") && !params.has("winter")) return;
  const lang = params.get("lang");
  const winter = params.get("winter");
  setPreferences({
    ...(validLanguage(lang) && { lang }),
    ...((winter === "1" || winter === "0") && { winter: winter === "1" }),
  });
  params.delete("lang");
  params.delete("winter");
  const rest = params.toString();
  history.replaceState(history.state, "", (path || "#/") + (rest ? "?" + rest : ""));
}
