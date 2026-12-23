import { tr } from "./i18n";
import { locale } from "./preferences";
// "Run the test" from the admin page: the same checks the teacher's autotest does, sent from the browser
// to this very domain. Every request and answer is kept for the report.
// The test RESETS THE HALL (all bookings and payments are deleted) and restores it at the end.
// Resets go through /api/admin/reset with the admin's login, so the team token never reaches the browser.

export interface Exchange {
  method: string;
  path: string;
  body?: unknown;
  withAuth: boolean; // sent with the admin's login token
  status: number; // 0 = no answer
  response: unknown;
  ms: number;
}

export type Verdict = "pass" | "fail" | "info";

export interface StepResult {
  title: string;
  expected: string;
  got: string;
  verdict: Verdict;
  exchanges: Exchange[]; // for mass checks only a sample is kept, the summary is in `got`
}

export interface TestOptions {
  authToken: string; // admin's login token
  restoreSeats: number;
  restoreHold: number;
  demo?: boolean; // the public gateway is disabled when purchases require a demo card
  holdSeconds?: number; // hold used during the test (short, to watch expiry)
  crowd?: number; // parallel requests in the concurrency checks
  sleep?: (ms: number) => Promise<void>;
  fetchImpl?: typeof fetch;
}

const TEST_SEATS = 20;

export async function runSelfTest(opts: TestOptions, onStep: (s: StepResult) => void): Promise<StepResult[]> {
  const doFetch = opts.fetchImpl ?? fetch.bind(globalThis);
  const sleep = opts.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  const hold = opts.holdSeconds ?? 4;
  const crowd = opts.crowd ?? 50;
  const results: StepResult[] = [];

  async function call(method: string, path: string, body?: unknown, withAuth = false): Promise<Exchange> {
    const headers: Record<string, string> = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (withAuth) headers.Authorization = `Bearer ${opts.authToken}`;
    const t0 = performance.now();
    let status = 0;
    let response: unknown = tr("нет ответа (сеть)");
    try {
      const r = await doFetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store" });
      status = r.status;
      const text = await r.text();
      try {
        response = text ? JSON.parse(text) : "";
      } catch {
        response = text.slice(0, 500);
      }
    } catch {
      // status stays 0
    }
    return { method, path, body, withAuth, status, response, ms: Math.round(performance.now() - t0) };
  }

  function step(title: string, expected: string, got: string, ok: boolean | null, exchanges: Exchange[]): StepResult {
    const s: StepResult = { title, expected, got, verdict: ok === null ? "info" : ok ? "pass" : "fail", exchanges };
    results.push(s);
    onStep(s);
    return s;
  }

  const field = (x: Exchange, key: string): unknown =>
    x.response && typeof x.response === "object" ? (x.response as Record<string, unknown>)[key] : undefined;

  async function crowdCall(n: number, make: () => Promise<Exchange>) {
    const all = await Promise.all(Array.from({ length: n }, make));
    const codes = new Map<number, number>();
    for (const x of all) codes.set(x.status, (codes.get(x.status) ?? 0) + 1);
    const summary = [...codes.entries()].sort((a, b) => a[0] - b[0]).map(([c, k]) => `${k}× ${c || tr("нет ответа")}`).join(", ");
    const sample = [...new Map(all.map((x) => [x.status, x])).values()]; // one example per status code
    return { all, codes, summary, sample, slowest: Math.max(...all.map((x) => x.ms)) };
  }

  // 1. token protection
  let x = await call("POST", "/test/reset", { seats: TEST_SEATS, hold_seconds: hold });
  step(tr("Сброс без токена"), "401", String(x.status), x.status === 401, [x]);

  x = await call("GET", "/api/admin/overview");
  step(tr("Админка без входа"), "401", String(x.status), x.status === 401, [x]);

  x = await call("POST", "/api/admin/reset", { seats: TEST_SEATS, hold_seconds: hold }, true);
  const resetOk = x.status === 200;
  step(tr("Сброс зала: {0} мест, бронь на {1} с", TEST_SEATS, hold), "200", String(x.status), resetOk, [x]);
  if (!resetOk) {
    const why = x.status === 401 || x.status === 403 ? tr("нет прав администратора") : tr("ответ {0}", x.status);
    step(tr("Тест остановлен"), tr("сброс проходит"), why, false, []);
    return results;
  }

  // 2. hall
  x = await call("GET", "/seats");
  const seats = Array.isArray(x.response) ? (x.response as { id: number; status: string }[]) : [];
  const allFree = seats.length === TEST_SEATS && seats.every((s) => s.status === "free");
  step(tr("Список мест после сброса"), tr("200, {0} свободных", TEST_SEATS), tr("{0}, мест {1}, свободных {2}", x.status, seats.length, seats.filter((s) => s.status === "free").length), x.status === 200 && allFree, [x]);

  // 3. booking
  x = await call("POST", "/bookings", { seat_id: 1 });
  const b1 = String(field(x, "id") ?? "");
  step(tr("Бронь места 1"), tr("201, статус held"), tr("{0}, статус {1}", x.status, String(field(x, "status"))), x.status === 201 && field(x, "status") === "held", [x]);

  x = await call("GET", `/bookings/${b1}`);
  step(tr("Чтение брони"), "200, held", `${x.status}, ${String(field(x, "status"))}`, x.status === 200 && field(x, "status") === "held", [x]);

  x = await call("POST", "/bookings", { seat_id: 1 });
  step(tr("Повторная бронь того же места"), "409", String(x.status), x.status === 409, [x]);

  // 4. rule 2: many people, one seat
  const race = await crowdCall(crowd, () => call("POST", "/bookings", { seat_id: 2 }));
  const winner = race.all.find((r) => r.status === 201);
  const b2 = winner ? String(field(winner, "id")) : "";
  step(
    tr("{0} человек одновременно бронируют место 2", crowd),
    `1× 201, ${crowd - 1}× 409`,
    tr("{0}; самый долгий ответ {1} мс", race.summary, race.slowest),
    race.codes.get(201) === 1 && race.codes.get(409) === crowd - 1,
    race.sample,
  );

  // 5. errors
  x = await call("POST", "/bookings", { seat_id: TEST_SEATS + 1000 });
  step(tr("Бронь несуществующего места"), "404", String(x.status), x.status === 404, [x]);
  x = await call("GET", "/bookings/not-a-uuid");
  step(tr("Бронь с неверным id"), tr("404, не 422"), String(x.status), x.status === 404, [x]);
  x = await call("POST", "/internal/reset");
  step(tr("Внутренний /internal закрыт снаружи"), tr("404 или 403"), String(x.status), x.status === 404 || x.status === 403, [x]);

  // A demo purchase always needs an owner, a code and a scoped checkout.
  // Public test bookings cannot debit a card, even if their status is held.
  if (opts.demo) {
    x = await call("POST", `/bookings/${b1}/pay`);
    step(tr("Прямая оплата без кода закрыта"), "401", String(x.status), x.status === 401, [x]);
    x = await call("POST", "/api/race", {}, true);
    const passed = x.status === 200 && field(x, "attempts") === 300 && field(x, "reserved") === 1
      && field(x, "paid") === 1 && field(x, "conflicts") === 299 && field(x, "errors") === 0;
    step(tr("Проверка брони для 300 покупателей"), "300 / 1 / 1 / 299 / 0",
      x.status === 200 ? ["attempts", "reserved", "paid", "conflicts", "errors"].map(k => field(x, k)).join(" / ") : String(x.status),
      passed, [x]);
  } else {
    x = await call("POST", `/bookings/${b1}/pay`);
    step(tr("Оплата брони места 1"), "202", String(x.status), x.status === 202, [x]);
    const pays = await crowdCall(Math.min(crowd, 20), () => call("POST", `/bookings/${b1}/pay`));
    step(
      tr("{0} одновременных оплат той же брони", Math.min(crowd, 20)),
      tr("все 202, платёж один"),
      tr("{0}; самый долгий {1} мс", pays.summary, pays.slowest),
      pays.codes.get(202) === Math.min(crowd, 20),
      pays.sample,
    );
    x = await call("POST", "/bookings/00000000-0000-4000-8000-000000000000/pay");
    step(tr("Оплата несуществующей брони"), "404", String(x.status), x.status === 404, [x]);
  }

  // 7. rule 5: webhook token
  x = await call("POST", "/webhooks/payment", { payment_id: "selftest", order_id: b1, status: "succeeded" });
  step(tr("Webhook без токена"), "401", String(x.status), x.status === 401, [x]);

  // 8. rule 3: expiry
  await sleep((hold + 1.5) * 1000);
  x = await call("GET", `/bookings/${b2}`);
  step(tr("Бронь места 2 через {0} с без оплаты", hold + 1.5), "expired", `${x.status}, ${String(field(x, "status"))}`, field(x, "status") === "expired", [x]);
  const seatsX = await call("GET", "/seats");
  const seat2 = Array.isArray(seatsX.response) ? (seatsX.response as { id: number; status: string }[]).find((s) => s.id === 2) : undefined;
  step(tr("Место 2 освободилось"), "free", String(seat2?.status), seat2?.status === "free", [seatsX]);
  if (!opts.demo) {
    x = await call("POST", `/bookings/${b2}/pay`);
    step(tr("Оплата истёкшей брони"), "409", String(x.status), x.status === 409, [x]);
  }
  x = await call("POST", "/bookings", { seat_id: 2 });
  step(tr("Место 2 можно забронировать снова"), "201", String(x.status), x.status === 201, [x]);

  if (!opts.demo) {
    x = await call("GET", `/bookings/${b1}`);
    const st = String(field(x, "status"));
    const meaning: Record<string, string> = {
      paid: tr("платёжка подтвердила оплату до конца брони"),
      held: tr("подтверждение от платёжки ещё не пришло"),
      expired: tr("бронь истекла до подтверждения; если деньги списались, сверка их вернёт"),
      refunded: tr("оплата пришла после истечения, деньги возвращены"),
    };
    step(tr("Итог оплаты места 1 (зависит от платёжки)"), tr("paid, held, expired или refunded"), `${st}: ${meaning[st] ?? tr("неизвестный статус")}`, null, [x]);
  }

  // 10. restore the hall
  x = await call("POST", "/api/admin/reset", { seats: opts.restoreSeats, hold_seconds: opts.restoreHold }, true);
  step(tr("Вернуть зал: {0} мест, бронь на {1} с", opts.restoreSeats, opts.restoreHold), "200", String(x.status), x.status === 200, [x]);
  return results;
}

export function reportText(results: StepResult[], startedAt: Date, ms: number): string {
  const pass = results.filter((r) => r.verdict === "pass").length;
  const fail = results.filter((r) => r.verdict === "fail").length;
  const lines = [
    tr("Проверка ticket-service, {0}, {1}", startedAt.toLocaleString(locale()), location.host),
    tr("Итог: {0} прошли, {1} не прошли, {2} с", pass, fail, (ms / 1000).toFixed(1)),
    "",
  ];
  results.forEach((r, i) => {
    const mark = r.verdict === "pass" ? "OK  " : r.verdict === "fail" ? "FAIL" : "INFO";
    lines.push(tr("{0} {1}. {2}: ждали {3}, получили {4}", mark, i + 1, r.title, r.expected, r.got));
    for (const e of r.exchanges) {
      lines.push(`     ${e.method} ${e.path}${e.withAuth ? tr(" [вход админа]") : ""}${e.body !== undefined ? " " + JSON.stringify(e.body) : ""}`);
      lines.push(tr("     → {0} за {1} мс: {2}", e.status, e.ms, JSON.stringify(e.response).slice(0, 300)));
    }
  });
  return lines.join("\n");
}
