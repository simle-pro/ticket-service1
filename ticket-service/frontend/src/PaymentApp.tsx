import { tr } from "./i18n";
import { ArrowLeft } from "lucide-react";
import { useSession } from "./auth";
import { CheckoutPage } from "./components/CheckoutPage";
import { WalletButton, WalletProvider } from "./components/Wallet";
import { useRoute } from "./route";
import { DisplayControls, Snowfall, useDisplay } from "./components/Preferences";
import { cinemaHref } from "./sites";

export function PaymentApp() {
  const winter = useDisplay(true);
  const route = useRoute();
  const session = useSession();
  const id = route.page === "checkout" ? route.param : session?.bookingId;
  return (
    <WalletProvider>
      {winter && <Snowfall />}
      <header className="cinema-header">
        <div className="cinema-width header-inner">
          <a className="wordmark" href={cinemaHref("#/")} aria-label={tr("Партер, главная")}><img src="/favicon.svg" alt="" width="38" height="34" />{tr("Партер")}</a>
          <div className="member-side"><DisplayControls /><WalletButton /></div>
        </div>
      </header>
      <main className="secondary-page">
        {id && session?.bookingId === id ? <CheckoutPage key={id} id={id} paymentStep /> : (
          <section className="page page--narrow">
            <h1>{tr("Оплата билета")}</h1>
            <p className="lead">{id ? tr("Ссылка больше не действует. Откройте бронь в разделе «Мои билеты» и снова перейдите к оплате.") :
              tr("Забронируйте место на афише, скопируйте 10-значный код и перейдите к оплате из своей брони.")}</p>
            <a className="btn btn--primary" href={cinemaHref(id ? "#/my" : "#/")}><ArrowLeft size={18} />{id ? tr("Мои билеты") : tr("Выбрать фильм")}</a>
          </section>
        )}
      </main>
    </WalletProvider>
  );
}
