import { PAYMENTS_ENABLED, seatLabel } from "./cinema";
import { ApiError, type BookingStatus } from "./api";

export const STATUS_LABEL: Record<BookingStatus, string> = {
  held: PAYMENTS_ENABLED ? "Ждёт оплаты" : "Забронировано",
  paid: "Оплачено",
  expired: "Время вышло",
  refunded: "Деньги возвращены",
  cancelled: "Отменено",
};

export function cancelDone(r: { refund: string | null }, seatId: number): string {
  if (r.refund === "refunded") return `Бронь отменена (${seatLabel(seatId)}), деньги вернулись.`;
  if (r.refund) return `Бронь отменена (${seatLabel(seatId)}). Деньги вернутся в течение нескольких минут.`;
  return `Бронь отменена (${seatLabel(seatId)}), место свободно.`;
}

export function cancelError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 409 || err.status === 503 || err.status === 404) return err.detail;
    if (err.status === 0) return "Нет связи с сервером. Бронь не отменена, попробуйте ещё раз.";
  }
  return "Отменить не получилось. Попробуйте ещё раз.";
}

/** Until when a paid ticket can still be returned by its buyer (null: no longer). */
export function refundUntil(paidAt: string | null, windowSeconds: number, now = Date.now()): number | null {
  if (!paidAt) return null;
  const until = Date.parse(paidAt) + windowSeconds * 1000;
  return until > now ? until : null;
}

export function reserveError(err: unknown, seatId: number): string {
  if (err instanceof ApiError) {
    if (err.status === 409) return `Это кресло только что заняли (${seatLabel(seatId)}). Выберите другое.`;
    if (err.status === 404) return `Такого кресла нет в зале (${seatLabel(seatId)}).`;
    if (err.status === 401) return "Сессия истекла. Обновите страницу и выберите место ещё раз.";
    if (err.status === 403) return err.detail;
    if (err.status === 503) return err.detail;
    if (err.status === 0) return "Нет связи с сервером. Проверьте интернет и попробуйте ещё раз.";
  }
  return "Не получилось забронировать место. Попробуйте ещё раз.";
}

export function payError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 402) return "Недостаточно средств. Пополните демо-карту и повторите оплату.";
    if (err.status === 403) return "Код не подошёл. Скопируйте 10 цифр из своей брони.";
    if (err.status === 429) return "Слишком много попыток. Попробуйте снова через 30 секунд.";
    if (err.status === 404) return "Бронь не найдена: зал, скорее всего, сбросили. Выберите место заново.";
    if (err.status === 409) return "Оплату сейчас начать нельзя. Если время брони не вышло, попробуйте ещё раз через пару секунд.";
    if (err.status === 0) return "Нет связи с сервером. Проверьте статус билета перед повторной оплатой.";
    if (err.status === 503) return err.detail;
  }
  return "Оплата не началась. Попробуйте ещё раз.";
}

export function resetError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 401 || err.status === 403) return "Нет прав администратора. Войдите под админом.";
    if (err.status === 409) return "Места сброшены, но платежи очистить не удалось. Нажмите «Сбросить зал» ещё раз.";
    if (err.status === 422) return "Проверьте числа: мест и секунд должно быть больше нуля.";
    if (err.status === 0) return "Нет связи с сервером.";
  }
  return "Сбросить зал не получилось. Попробуйте ещё раз.";
}

export function seatsWord(n: number): string {
  const d = n % 10;
  const dd = n % 100;
  if (d === 1 && dd !== 11) return "место";
  if (d >= 2 && d <= 4 && (dd < 12 || dd > 14)) return "места";
  return "мест";
}
