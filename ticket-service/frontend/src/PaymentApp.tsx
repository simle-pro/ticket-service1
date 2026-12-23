import { ArrowLeft } from "lucide-react";
import { useSession } from "./auth";
import { CheckoutPage } from "./components/CheckoutPage";
import { WalletButton, WalletProvider } from "./components/Wallet";
import { useRoute } from "./route";
import { CINEMA } from "./sites";

export function PaymentApp() {
  const route = useRoute();
  const session = useSession();
  const id = route.page === "checkout" ? route.param : session?.bookingId;
  return (
    <WalletProvider>
      <header className="cinema-header">
        <div className="cinema-width header-inner">
          <a className="wordmark" href={CINEMA} aria-label="Партер, главная"><img src="/favicon.svg" alt="" width="38" height="34" />Партер</a>
          <div className="member-side"><WalletButton /></div>
        </div>
      </header>
      <main className="secondary-page">
        {id && session?.bookingId === id ? <CheckoutPage key={id} id={id} paymentStep /> : (
          <section className="page page--narrow">
            <h1>Оплата билета</h1>
            <p className="lead">{id ? "Ссылка больше не действует. Откройте бронь в разделе «Мои билеты» и снова перейдите к оплате." :
              "Забронируйте место на афише, скопируйте 10-значный код и перейдите к оплате из своей брони."}</p>
            <a className="btn btn--primary" href={CINEMA + (id ? "#/my" : "")}><ArrowLeft size={18} />{id ? "Мои билеты" : "Выбрать фильм"}</a>
          </section>
        )}
      </main>
    </WalletProvider>
  );
}
