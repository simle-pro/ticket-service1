import { tr } from "./i18n";
import "@fontsource/golos-text/400.css";
import "@fontsource/golos-text/500.css";
import "@fontsource/golos-text/600.css";
import "@fontsource/unbounded/500.css";
import "@fontsource/unbounded/700.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";
import "./cinema.css";
import "./catalog.css";
import "./secondary.css";
import "./demo.css";
import "./winter.css";
import { readPreferenceHash } from "./preferences";
import { auth } from "./auth";
import { PaymentApp } from "./PaymentApp";
import { paymentSite, takeHandoff } from "./sites";

const root = createRoot(document.getElementById("root")!);

async function start() {
  readPreferenceHash();
  if (paymentSite) {
    document.title = tr("Оплата билета · Партер");
    const handoff = takeHandoff();
    if (handoff) {
      root.render(<main className="secondary-page"><p className="hall-empty">{tr("Открываем оплату…")}</p></main>);
      try {
        await auth.exchange(handoff.ticket, handoff.id);
      } catch {
        // No active session. PaymentApp offers a safe return to the owner's bookings.
      }
    }
  }
  root.render(<StrictMode>{paymentSite ? <PaymentApp /> : <App />}</StrictMode>);
}

void start();
