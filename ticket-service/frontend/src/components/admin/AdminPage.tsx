import { AdminBookings } from "./AdminBookings";
import { AdminOverview } from "./AdminOverview";
import { AdminPayments } from "./AdminPayments";
import { AdminUsers } from "./AdminUsers";

const TABS = [
  { id: null, label: "Обзор" },
  { id: "bookings", label: "Брони" },
  { id: "payments", label: "Платежи" },
  { id: "users", label: "Пользователи" },
] as const;

export function AdminPage({ tab, myId, onReset }: { tab: string | null; myId: string; onReset: () => void }) {
  const current = TABS.find((t) => t.id === tab) ?? TABS[0];
  return (
    <section className="page page--admin">
      <h1>Админка</h1>
      <nav className="tabs" aria-label="Разделы админки">
        {TABS.map((t) => (
          <a key={t.label} href={t.id ? `#/admin/${t.id}` : "#/admin"} aria-current={t === current ? "page" : undefined}>
            {t.label}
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
  return new Date(iso).toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function short(id: string | null): string {
  return id ? id.slice(0, 8) : "—";
}
