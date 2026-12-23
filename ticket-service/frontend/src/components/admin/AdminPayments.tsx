import { tr } from "../../i18n";
import { getFilm } from "../../cinema";
import { admin, type AdminPayment } from "../../auth";
import { short, when } from "./AdminPage";
import { TableShell, useAdminRows } from "./AdminTable";

function meaning(p: AdminPayment): { label: string; tone: string } {
  if (p.status === "succeeded" && p.counted) return { label: tr("Оплачен, билет выдан"), tone: "paid" };
  if (p.status === "succeeded" && p.needs_refund) return { label: tr("Нужен возврат"), tone: "held" };
  if (p.status === "succeeded") return { label: tr("Оплачен, подтверждаем бронь"), tone: "held" };
  if (p.status === "refunded") return { label: p.booking_marked_refunded ? tr("Возвращён") : tr("Возвращён, сообщаем залу"), tone: "refunded" };
  if (p.status === "failed") return { label: tr("Не прошёл"), tone: "expired" };
  if (p.status === "processing") return { label: tr("Ждём платёжку"), tone: "held" };
  return { label: tr("Создаётся"), tone: "held" };
}

export function AdminPayments() {
  const { rows, error, at } = useAdminRows<AdminPayment>(admin.payments);
  const sum = (pred: (p: AdminPayment) => boolean) => (rows ?? []).filter(pred).length;
  return (
    <TableShell
      rows={rows}
      error={error}
      at={at}
      empty={tr("Платежей пока нет.")}
      toolbar={
        rows && (
          <dl className="stats stats--inline">
            <div><dt>{tr("Всего")}</dt><dd>{rows.length}</dd></div>
            <div><dt>{tr("Засчитано")}</dt><dd>{sum((p) => p.counted)}</dd></div>
            <div><dt>{tr("В работе")}</dt><dd>{sum((p) => p.status === "creating" || p.status === "processing")}</dd></div>
            <div><dt>{tr("Возвраты")}</dt><dd>{sum((p) => p.status === "refunded" || p.needs_refund)}</dd></div>
          </dl>
        )
      }
    >
      <table className="data">
        <thead>
          <tr>
            <th scope="col">{tr("Фильм")}</th>
            <th scope="col">{tr("Место")}</th>
            <th scope="col">{tr("Состояние")}</th>
            <th scope="col">{tr("Покупатель")}</th>
            <th scope="col">{tr("Создан")}</th>
            <th scope="col">{tr("Изменён")}</th>
            <th scope="col">{tr("Платёж")}</th>
            <th scope="col">{tr("В платёжке")}</th>
            <th scope="col">{tr("Бронь")}</th>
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
                <td>{p.username ?? <span className="muted">{tr("без аккаунта (API)")}</span>}</td>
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
