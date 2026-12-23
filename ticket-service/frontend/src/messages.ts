import { tr, translateDetail } from "./i18n";
import { PAYMENTS_ENABLED, seatLabel } from "./cinema";
import { ApiError, serverNow, type BookingStatus } from "./api";

export const STATUS_LABEL: Record<BookingStatus, string> = {
  get held() { return PAYMENTS_ENABLED ? tr("Ждёт оплаты") : tr("Забронировано"); },
  get paid() { return tr("Оплачено"); },
  get expired() { return tr("Время вышло"); },
  get refunded() { return tr("Деньги возвращены"); },
  get cancelled() { return tr("Отменено"); },
};

export function cancelDone(r: { refund: string | null }, seatId: number): string {
  if (r.refund === "refunded") return tr("Бронь отменена ({0}), деньги вернулись.", seatLabel(seatId));
  if (r.refund) return tr("Бронь отменена ({0}). Деньги вернутся в течение нескольких минут.", seatLabel(seatId));
  return tr("Бронь отменена ({0}), место свободно.", seatLabel(seatId));
}

export function cancelError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 409 || err.status === 503 || err.status === 404) return translateDetail(err.detail);
    if (err.status === 0) return tr("Нет связи с сервером. Бронь не отменена, попробуйте ещё раз.");
  }
  return tr("Отменить не получилось. Попробуйте ещё раз.");
}

/** Until when a paid ticket can still be returned by its buyer (null: no longer). */
export function refundUntil(paidAt: string | null, windowSeconds: number, now = serverNow()): number | null {
  if (!paidAt) return null;
  const until = Date.parse(paidAt) + windowSeconds * 1000;
  return until > now ? until : null;
}

export function reserveError(err: unknown, seatId: number): string {
  if (err instanceof ApiError) {
    if (err.status === 409) return tr("Это кресло только что заняли ({0}). Выберите другое.", seatLabel(seatId));
    if (err.status === 404) return tr("Такого кресла нет в зале ({0}).", seatLabel(seatId));
    if (err.status === 401) return tr("Сессия истекла. Обновите страницу и выберите место ещё раз.");
    if (err.status === 403) return translateDetail(err.detail);
    if (err.status === 503) return translateDetail(err.detail);
    if (err.status === 0) return tr("Нет связи с сервером. Проверьте интернет и попробуйте ещё раз.");
  }
  return tr("Не получилось забронировать место. Попробуйте ещё раз.");
}

export function payError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 402) return tr("Недостаточно средств. Пополните демо-карту и повторите оплату.");
    if (err.status === 403) return tr("Код не подошёл. Скопируйте 10 цифр из своей брони.");
    if (err.status === 429) return tr("Слишком много попыток. Попробуйте снова через 30 секунд.");
    if (err.status === 404) return tr("Бронь не найдена: зал, скорее всего, сбросили. Выберите место заново.");
    if (err.status === 409) return tr("Оплату сейчас начать нельзя. Если время брони не вышло, попробуйте ещё раз через пару секунд.");
    if (err.status === 0) return tr("Нет связи с сервером. Проверьте статус билета перед повторной оплатой.");
    if (err.status === 503) return translateDetail(err.detail);
  }
  return tr("Оплата не началась. Попробуйте ещё раз.");
}

export function resetError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 401 || err.status === 403) return tr("Нет прав администратора. Войдите под админом.");
    if (err.status === 409) return tr("Места сброшены, но платежи очистить не удалось. Нажмите «Сбросить зал» ещё раз.");
    if (err.status === 422) return tr("Проверьте числа: мест и секунд должно быть больше нуля.");
    if (err.status === 0) return tr("Нет связи с сервером.");
  }
  return tr("Сбросить зал не получилось. Попробуйте ещё раз.");
}

export function seatsWord(n: number): string {
  const d = n % 10;
  const dd = n % 100;
  if (d === 1 && dd !== 11) return tr("место");
  if (d >= 2 && d <= 4 && (dd < 12 || dd > 14)) return tr("места");
  return tr("мест");
}
