import { tr } from "../../i18n";
import { locale } from "../../preferences";
import { Armchair, CreditCard, LayoutDashboard, Users } from "lucide-react";
import { AdminBookings } from "./AdminBookings";
import { AdminOverview } from "./AdminOverview";
import { AdminPayments } from "./AdminPayments";
import { AdminUsers } from "./AdminUsers";

export function AdminPage({ tab, myId, onReset }: { tab: string | null; myId: string; onReset: () => void }) {
  const TABS = [
    { id: null, label: tr("Обзор"), Icon: LayoutDashboard },
    { id: "bookings", label: tr("Брони"), Icon: Armchair },
    { id: "payments", label: tr("Платежи"), Icon: CreditCard },
    { id: "users", label: tr("Пользователи"), Icon: Users },
  ] as const;
  const current = TABS.find((t) => t.id === tab) ?? TABS[0];
  return (
    <section className="page page--admin">
      <h1>{tr("Управление")}</h1>
      <nav className="tabs" aria-label={tr("Разделы админки")}>
        {TABS.map((t) => (
          <a key={t.label} href={t.id ? `#/admin/${t.id}` : "#/admin"} aria-current={t === current ? "page" : undefined}>
            <t.Icon aria-hidden="true" size={17} /> {t.label}
          </a>
        ))}
      </nav>
      {current.id === "bookings" ? (
        <AdminBookings />
      ) : current.id === "payments" ? (
        <AdminPayments />
      ) : current.id === "users" ? (
        <AdminUsers myId={myId} />
      ) : (
        <AdminOverview onReset={onReset} />
      )}
    </section>
  );
}

export function when(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(locale(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function short(id: string | null): string {
  return id ? id.slice(0, 8) : "—";
}
