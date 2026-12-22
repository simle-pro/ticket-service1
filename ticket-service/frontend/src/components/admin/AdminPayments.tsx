import { getFilm } from "../../cinema";
import { admin, type AdminPayment } from "../../auth";
import { short, when } from "./AdminPage";
import { TableShell, useAdminRows } from "./AdminTable";

function meaning(p: AdminPayment): { label: string; tone: string } {
  if (p.status === "succeeded" && p.counted) return { label: "Оплачен, билет выдан", tone: "paid" };
  if (p.status === "succeeded" && p.needs_refund) return { label: "Нужен возврат", tone: "held" };
  if (p.status === "succeeded") return { label: "Оплачен, подтверждаем бронь", tone: "held" };
  if (p.status === "refunded") return { label: p.booking_marked_refunded ? "Возвращён" : "Возвращён, сообщаем залу", tone: "refunded" };
  if (p.status === "failed") return { label: "Не прошёл", tone: "expired" };
  if (p.status === "processing") return { label: "Ждём платёжку", tone: "held" };
  return { label: "Создаётся", tone: "held" };
}

export function AdminPayments() {
  const { rows, error, at } = useAdminRows<AdminPayment>(admin.payments);
  const sum = (pred: (p: AdminPayment) => boolean) => (rows ?? []).filter(pred).length;
  return (
    <TableShell
      rows={rows}
      error={error}
      at={at}
      empty="Платежей пока нет."
      toolbar={
        rows && (
          <dl className="stats stats--inline">
            <div><dt>Всего</dt><dd>{rows.length}</dd></div>
            <div><dt>Засчитано</dt><dd>{sum((p) => p.counted)}</dd></div>
            <div><dt>В работе</dt><dd>{sum((p) => p.status === "creating" || p.status === "processing")}</dd></div>
            <div><dt>Возвраты</dt><dd>{sum((p) => p.status === "refunded" || p.needs_refund)}</dd></div>
          </dl>
        )
      }
    >
      <table className="data">
        <thead>
          <tr>
            <th scope="col">Фильм</th>
            <th scope="col">Место</th>
            <th scope="col">Состояние</th>
            <th scope="col">Покупатель</th>
            <th scope="col">Создан</th>
            <th scope="col">Изменён</th>
            <th scope="col">Платёж</th>
            <th scope="col">В платёжке</th>
            <th scope="col">Бронь</th>
          </tr>
        </thead>
        <tbody>
          {(rows ?? []).map((p) => {
            const m = meaning(p);
            return (
              <tr key={p.id}>
                <td>{p.film_id == null ? "—" : getFilm(p.film_id).title}</td>
                <td className="num">{p.seat_id ?? "—"}</td>
                <td><span className={`badge badge--${m.tone}`}>{m.label}</span> <span className="muted small">{p.status}</span></td>
                <td>{p.username ?? <span className="muted">без аккаунта (API)</span>}</td>
                <td>{when(p.created_at)}</td>
                <td>{when(p.updated_at)}</td>
                <td><code title={p.id}>{short(p.id)}</code></td>
                <td><code title={p.external_payment_id ?? ""}>{p.external_payment_id ?? "—"}</code></td>
                <td><code title={p.booking_id}>{short(p.booking_id)}</code></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableShell>
  );
}
