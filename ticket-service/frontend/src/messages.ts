import { ApiError, type BookingStatus } from "./api";

export const STATUS_LABEL: Record<BookingStatus, string> = {
  held: "Ждёт оплаты",
  paid: "Оплачено",
  expired: "Время вышло",
  refunded: "Деньги возвращены",
};

export function reserveError(err: unknown, seatId: number): string {
  if (err instanceof ApiError) {
    if (err.status === 409) return `Место ${seatId} только что заняли. Выберите другое.`;
    if (err.status === 404) return `Места ${seatId} нет в зале.`;
    if (err.status === 401) return "Войдите, чтобы купить билет.";
    if (err.status === 403) return err.detail;
    if (err.status === 503) return err.detail;
    if (err.status === 0) return "Нет связи с сервером. Проверьте интернет и попробуйте ещё раз.";
  }
  return "Не получилось забронировать место. Попробуйте ещё раз.";
}

export function payError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 404) return "Бронь не найдена: зал, скорее всего, сбросили. Выберите место заново.";
    if (err.status === 409) return "Оплату сейчас начать нельзя. Если время брони не вышло, попробуйте ещё раз через пару секунд.";
    if (err.status === 0) return "Нет связи с сервером. Оплата не началась, попробуйте ещё раз.";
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
