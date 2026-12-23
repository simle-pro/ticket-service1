import { tr } from "../../i18n";
import { getFilm } from "../../cinema";
import { useState } from "react";
import { CancelButton } from "../CancelButton";
import { admin, type AdminBooking } from "../../auth";
import { STATUS_LABEL } from "../../messages";
import { short, when } from "./AdminPage";
import { TableShell, useAdminRows } from "./AdminTable";

export function AdminBookings() {
  const FILTERS = [
    ["all", tr("Все")],
    ["held", tr("Ждут оплаты")],
    ["paid", tr("Оплачены")],
    ["expired", tr("Истекли")],
    ["cancelled", tr("Отменены")],
    ["refunded", tr("Возвраты")],
  ] as const;
  const { rows, error, at, reload } = useAdminRows<AdminBooking>(admin.bookings);
  const [note, setNote] = useState<string | null>(null);
  const [filter, setFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const shown = (rows ?? []).filter(
    (b) =>
      (filter === "all" || b.status === filter) &&
      (!q || getFilm(b.film_id).title.toLowerCase().includes(q) || String(b.seat_id) === q || b.id.startsWith(q) || (b.username ?? tr("без аккаунта")).toLowerCase().includes(q)),
  );
  return (
    <TableShell
      rows={rows && shown}
      error={error}
      at={at}
      empty={tr("Броней с такими условиями нет.")}
      note={note}
      toolbar={
        <>
          <div className="chips" role="group" aria-label={tr("Статус")}>
            {FILTERS.map(([id, label]) => (
              <button key={id} type="button" className="chip" aria-pressed={filter === id} onClick={() => setFilter(id)}>
                {label}
                {rows && <span className="chip-count">{id === "all" ? rows.length : rows.filter((b) => b.status === id).length}</span>}
              </button>
            ))}
          </div>
          <input className="table-search" type="search" placeholder={tr("Фильм, место, логин, ID")} value={query} onChange={(e) => setQuery(e.target.value)} aria-label={tr("Поиск")} />
        </>
      }
    >
      <table className="data">
        <thead>
          <tr>
            <th scope="col">{tr("Фильм")}</th>
            <th scope="col">{tr("Место")}</th>
            <th scope="col">{tr("Статус")}</th>
            <th scope="col">{tr("Покупатель")}</th>
            <th scope="col">{tr("Создана")}</th>
            <th scope="col">{tr("Срок оплаты")}</th>
            <th scope="col">{tr("Оплачена")}</th>
            <th scope="col">{tr("Бронь")}</th>
            <th scope="col"><span className="visually-hidden">{tr("Действия")}</span></th>
          </tr>
        </thead>
        <tbody>
          {shown.map((b) => (
            <tr key={b.id}>
              <td>{getFilm(b.film_id).title}</td>
              <td className="num">{b.seat_id}</td>
              <td><span className={`badge badge--${b.status}`}>{STATUS_LABEL[b.status]}</span></td>
              <td>{b.username ?? <span className="muted">{tr("без аккаунта (API)")}</span>}</td>
              <td>{when(b.created_at)}</td>
              <td>{when(b.expires_at)}</td>
              <td>{when(b.paid_at)}</td>
              <td><code title={b.id}>{short(b.id)}</code></td>
              <td>
                {(b.status === "held" || b.status === "paid") && (
                  <CancelButton
                    filmId={b.film_id}
                    id={b.id}
                    seatId={b.seat_id}
                    paid={b.status === "paid"}
                    label={b.status === "paid" ? tr("Вернуть") : tr("Отменить")}
                    onDone={(m) => {
                      setNote(m);
                      reload();
                    }}
                    onError={setNote}
                  />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableShell>
  );
}
