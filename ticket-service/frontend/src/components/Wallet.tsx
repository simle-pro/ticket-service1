import { tr, translateDetail } from "../i18n";
import { locale } from "../preferences";
import { Check, CreditCard, Plus, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, type Wallet } from "../api";
import { auth, me, useSession } from "../auth";
import { usePoll } from "../hooks";

export function money(amount: number) {
  return tr("{0} сомони", amount.toLocaleString(locale()));
}

interface WalletState {
  card: Wallet | null;
  open: () => void;
  refresh: () => void;
}

const WalletContext = createContext<WalletState>({ card: null, open() {}, refresh() {} });
export const useWallet = () => useContext(WalletContext);

export function WalletProvider({ children }: { children: ReactNode }) {
  const session = useSession();
  const [current, setCurrent] = useState<{ token: string; card: Wallet } | null>(null);
  const [failed, setFailed] = useState(false);
  const [opened, setOpened] = useState(false);
  const version = useRef(0);
  const card = current?.token === session?.token ? current?.card ?? null : null;

  const refresh = useCallback(async () => {
    const token = auth.get()?.token;
    if (!token) return;
    const request = ++version.current;
    try {
      const result = await me.wallet();
      if (request !== version.current || token !== auth.get()?.token) return;
      setCurrent({ token, card: result });
      setFailed(false);
    } catch {
      if (request === version.current) setFailed(true);
    }
  }, []);

  useEffect(() => {
    setOpened(false);
    setFailed(false);
  }, [session?.token]);
  usePoll(refresh, 20_000, !!session, session?.token);

  function topUpComplete(next: Wallet) {
    if (session && session.token === auth.get()?.token) {
      version.current++;
      setCurrent({ token: session.token, card: next });
      setFailed(false);
    }
  }

  return (
    <WalletContext.Provider value={{ card, open: () => { setOpened(true); void refresh(); }, refresh }}>
      {children}
      {opened && <CardDialog card={card} close={() => setOpened(false)} failed={failed} reload={refresh} onSuccess={topUpComplete} />}
    </WalletContext.Provider>
  );
}

export function WalletButton() {
  const { card, open } = useWallet();
  const session = useSession();
  if (!session || (card && !card.is_demo)) return null;
  const balance = card ? money(card.balance) : tr("Демо-карта");
  return (
    <button type="button" className="wallet-button" onClick={open} aria-label={card ? tr("Демо-карта, {0}. Пополнить", balance) : tr("Пополнить демо-карту")} title={tr("Пополнить демо-карту")}>
      <CreditCard size={18} aria-hidden="true" /><span>{balance}</span><Plus size={16} aria-hidden="true" />
    </button>
  );
}

function newId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  // Local network previews may serve the app over HTTP.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const id = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
  return [id.slice(0, 8), id.slice(8, 12), id.slice(12, 16), id.slice(16, 20), id.slice(20)].join("-");
}

interface CardProps {
  card: Wallet | null;
  close: () => void;
  failed: boolean;
  reload: () => void;
  onSuccess: (card: Wallet) => void;
}

function CardDialog({ card, close, failed, reload, onSuccess }: CardProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [amount, setAmount] = useState("100");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [added, setAdded] = useState(0);
  const transaction = useRef<{ id: string; amount: number } | null>(null);

  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);

  function change(value: string) {
    setAmount(value);
    setError("");
    setAdded(0);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const value = Number(amount);
    if (busy || !Number.isInteger(value) || value < 1 || value > 10000) return;
    if (transaction.current?.amount !== value) transaction.current = { id: newId(), amount: value };
    setBusy(true);
    setError("");
    try {
      const result = await me.topUp(value, transaction.current.id);
      transaction.current = null;
      onSuccess(result);
      setAdded(value);
    } catch (err) {
      setError(err instanceof ApiError && [400, 409, 429].includes(err.status) ? translateDetail(err.detail) : tr("Не удалось подтвердить пополнение. Попробуйте ещё раз."));
      reload();
    } finally {
      setBusy(false);
    }
  }

  return (
    <dialog className="secondary-page card-dialog" ref={dialog} aria-labelledby="card-title"
      onCancel={close} onClick={event => { if (event.target === event.currentTarget) close(); }}>
      <div className="card-content">
        <div className="card-head">
          <h2 id="card-title">{tr("Демо-карта")}</h2>
          <button type="button" onClick={close} aria-label={tr("Закрыть")}><X size={21} /></button>
        </div>
        {card?.is_demo ? <>
          <div className="demo-card">
            <strong><img src="/favicon.svg" width="28" alt="" />{tr("Партер")}</strong>
            <div><span>{tr("Баланс")}</span><b>{money(card.balance)}</b></div>
            <small>•••• &nbsp; •••• &nbsp; •••• &nbsp; {card.last4}</small>
          </div>
          {added > 0 ? <>
            <p className="form-ok" role="status"><Check size={19} /> {tr("Зачислено {0}", money(added))}</p>
            <button type="button" className="btn btn--primary" onClick={close}>{tr("Готово")}</button>
          </> : (
            <form className="form" onSubmit={submit}>
              <label>{tr("Сумма, сомони")}
                <input type="number" inputMode="numeric" required min="1" max="10000" step="1" value={amount} onChange={e => change(e.target.value)} disabled={busy} />
              </label>
              <div className="top-up-options">
                {[100, 300, 500, 1000].map(value => <button key={value} type="button" disabled={busy}
                  aria-pressed={String(value) === amount} onClick={() => change(String(value))}>{value}</button>)}
              </div>
              <p className="hint">{tr("Деньги виртуальные. За один раз можно добавить от 1 до 10 000 сомони.")}</p>
              {error && <p className="form-error" role="alert">{error}</p>}
              <button className="btn btn--primary" disabled={busy}>{busy ? tr("Пополняем…") : tr("Пополнить")}</button>
            </form>
          )}
        </> : failed || card ? <>
          <p className="muted">{tr("Демо-карта сейчас недоступна.")}</p>
          <button type="button" className="btn" onClick={reload}>{tr("Повторить")}</button>
        </> : <p className="muted">{tr("Загружаем карту…")}</p>}
      </div>
    </dialog>
  );
}
