import { tr, translateDetail } from "../../i18n";
import { useEffect, useState } from "react";
import { ApiError } from "../../api";
import { admin, type AdminUser, type Role } from "../../auth";
import { when } from "./AdminPage";
import { TableShell, useAdminRows } from "./AdminTable";

export function AdminUsers({ myId }: { myId: string }) {
  const { rows, error, at } = useAdminRows<AdminUser>(admin.users, 5000);
  const [local, setLocal] = useState<Record<string, AdminUser>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => setLocal({}), [at]); // fresh rows from the server replace local edits

  async function change(u: AdminUser, patch: { role?: Role; blocked?: boolean }, done: string) {
    setBusy(u.id);
    setMessage(null);
    try {
      const updated = await admin.patchUser(u.id, patch);
      setLocal((m) => ({ ...m, [u.id]: { ...u, ...updated } }));
      setMessage({ ok: true, text: done });
    } catch (err) {
      setMessage({ ok: false, text: err instanceof ApiError ? translateDetail(err.detail) : tr("Не получилось") });
    } finally {
      setBusy(null);
    }
  }

  const list = (rows ?? []).map((u) => local[u.id] ?? u);
  return (
    <TableShell
      rows={rows}
      error={error}
      at={at}
      empty={tr("Пользователей нет.")}
      toolbar={message && <p className={message.ok ? "form-ok" : "form-error"} role="status">{message.text}</p>}
    >
      <table className="data">
        <thead>
          <tr>
            <th scope="col">{tr("Логин")}</th>
            <th scope="col">{tr("Роль")}</th>
            <th scope="col">{tr("Доступ")}</th>
            <th scope="col">{tr("Броней")}</th>
            <th scope="col">{tr("Зарегистрирован")}</th>
            <th scope="col"><span className="visually-hidden">{tr("Действия")}</span></th>
          </tr>
        </thead>
        <tbody>
          {list.map((u) => {
            const self = u.id === myId;
            return (
              <tr key={u.id} className={u.blocked ? "row--muted" : undefined}>
                <td>
                  {u.username}
                  {self && <span className="muted small"> {tr("(вы)")}</span>}
                </td>
                <td>
                  <select
                    aria-label={tr("Роль {0}", u.username)}
                    value={u.role}
                    disabled={self || busy === u.id}
                    onChange={(e) => change(u, { role: e.target.value as Role }, tr("{0}: роль «{1}»", u.username, e.target.value === "admin" ? tr("админ") : tr("покупатель")))}
                  >
                    <option value="buyer">{tr("Покупатель")}</option>
                    <option value="admin">{tr("Админ")}</option>
                  </select>
                </td>
                <td>{u.blocked ? <span className="badge badge--expired">{tr("Заблокирован")}</span> : <span className="badge badge--paid">{tr("Активен")}</span>}</td>
                <td className="num">{u.bookings}</td>
                <td>{when(u.created_at)}</td>
                <td>
                  {!self && (
                    <button
                      type="button"
                      className="btn btn--small"
                      disabled={busy === u.id}
                      onClick={() => change(u, { blocked: !u.blocked }, u.blocked ? tr("{0} разблокирован", u.username) : tr("{0} заблокирован", u.username))}
                    >
                      {u.blocked ? tr("Разблокировать") : tr("Заблокировать")}
                    </button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableShell>
  );
}
