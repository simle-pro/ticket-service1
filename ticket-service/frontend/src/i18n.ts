import { phrases } from "./locales";
import { preferences } from "./preferences";

type Phrase = keyof typeof phrases;

export function tr(phrase: Phrase, ...args: (string | number | null | undefined)[]): string {
  const { lang } = preferences();
  const text = lang === "ru" ? phrase : phrases[phrase][lang === "tg" ? 0 : 1];
  if (!args.length) return text;
  return text.replace(/\{(\d+)\}/g, (_, index) => String(args[Number(index)] ?? ""));
}

// Match known API messages only. Preserve the original detail for API callers.
export function translateDetail(detail: string) {
  return Object.hasOwn(phrases, detail) ? tr(detail as Phrase) : detail;
}
