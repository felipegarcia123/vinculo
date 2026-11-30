"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type LoyaltyDemoCashierConfig, type LoyaltyDemoPurchase, type LoyaltyRedemptionResult } from "@/lib/api";
import { QrCameraScanner } from "@/components/QrCameraScanner";
import { Icon, PageSkeleton } from "@/components/ProductUI";

type Mode = "visit" | "redemption";
const cop = (value: string) => new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 }).format(Number(value));

export default function VinculoDemoCashierPage() {
  const [config, setConfig] = useState<LoyaltyDemoCashierConfig | null>(null);
  const [configLoading, setConfigLoading] = useState(true);
  const [mode, setMode] = useState<Mode>("visit");
  const [visitToken, setVisitToken] = useState("");
  const [redemptionToken, setRedemptionToken] = useState("");
  const [purchase, setPurchase] = useState<LoyaltyDemoPurchase | null>(null);
  const [redemption, setRedemption] = useState<LoyaltyRedemptionResult | null>(null);
  const [scanPurpose, setScanPurpose] = useState<Mode | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);

  const loadConfig = useCallback(async () => {
    setConfigLoading(true);
    try { setConfig(await api.loyaltyDemoCashierConfig()); setError(""); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible cargar la configuración de caja."); }
    finally { setConfigLoading(false); }
  }, []);
  useEffect(() => { void loadConfig(); }, [loadConfig]);

  const closeScanner = useCallback(() => setScanPurpose(null), []);
  const handleScan = useCallback((token: string, purpose: Mode) => {
    setMode(purpose);
    if (purpose === "visit") setVisitToken(token);
    else setRedemptionToken(token);
    setPurchase(null); setRedemption(null); setError("");
    setMessage("Código leído. Revisa la operación y confírmala cuando esté todo correcto.");
    setScanPurpose(null);
  }, []);

  function changeMode(next: Mode) {
    if (busy) return;
    setMode(next); setScanPurpose(null); setMessage(""); setError("");
    setPurchase(null); setRedemption(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busyRef.current || scanPurpose) return;
    const token = (mode === "visit" ? visitToken : redemptionToken).trim();
    if (!token) return;
    busyRef.current = true;
    setBusy(true); setError(""); setMessage(""); setPurchase(null); setRedemption(null); closeScanner();
    try {
      if (mode === "visit") {
        const result = await api.loyaltyDemoPurchase(token);
        setPurchase(result);
        setMessage(result.already_processed ? "Este código ya se había procesado. No se agregó otro sello." : "Compra ficticia registrada. El sello ya está en la cartilla.");
        setVisitToken("");
      } else {
        const result = await api.consumeLoyaltyRedemption(token);
        setRedemption(result);
        setMessage(result.already_consumed ? "Este canje ya estaba validado. No se descontaron sellos de nuevo." : "Canje completado correctamente.");
        setRedemptionToken("");
      }
    } catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible completar la operación."); }
    finally { busyRef.current = false; setBusy(false); }
  }

  const token = mode === "visit" ? visitToken : redemptionToken;
  const setToken = mode === "visit" ? setVisitToken : setRedemptionToken;

  return <main className="product-page cashier-page">
    <div className="page-intro cashier-intro"><div><span className="eyebrow">{config?.merchant_name ?? "Punto de atención"} · demostración</span><h1>Caja de fidelización<span className="heading-period">.</span></h1><p>Escanea, verifica y confirma. Cada operación queda clara para ti y para el cliente.</p></div><span className="status-pill"><span className="status-dot" /> Caja lista</span></div>

    {configLoading && <PageSkeleton />}
    {error && <div className="notice notice--error" role="alert"><Icon name="refresh" /><div><strong>No pudimos completar esta operación</strong><p>{error}</p></div>{!config && <button type="button" className="text-button" onClick={() => void loadConfig()}>Reintentar</button>}</div>}

    <div className="cashier-layout">
      <div className="cashier-main">
        <div className="operation-tabs" role="group" aria-label="Tipo de operación">
          <button type="button" aria-pressed={mode === "visit"} className={mode === "visit" ? "operation-tab operation-tab--active" : "operation-tab"} onClick={() => changeMode("visit")}><Icon name="scan" /> Registrar visita</button>
          <button type="button" aria-pressed={mode === "redemption"} className={mode === "redemption" ? "operation-tab operation-tab--active" : "operation-tab"} onClick={() => changeMode("redemption")}><Icon name="gift" /> Canjear recompensa</button>
        </div>

        <section className="operation-card" aria-label={mode === "visit" ? "Registrar visita" : "Canjear recompensa"}>
          <div className="operation-card__heading"><span className="icon-tile icon-tile--green"><Icon name={mode === "visit" ? "scan" : "gift"} size={25} /></span><span className="eyebrow">Paso 01 · Escanear</span><h2>{mode === "visit" ? "Escanea el QR de visita" : "Escanea el QR de canje"}</h2><p>{mode === "visit" ? "Pide al cliente el código temporal de su cartilla." : "Pide el código generado desde la recompensa del cliente."}</p></div>

          {scanPurpose ? <QrCameraScanner purpose={scanPurpose} onScan={handleScan} onClose={closeScanner} /> : <button type="button" className="scan-launch" disabled={busy} onClick={() => setScanPurpose(mode)}><span className="scan-launch__reticle"><Icon name="qr" size={38} /></span><strong>Abrir cámara</strong><span>Enfoca el QR para completar el campo automáticamente</span><span className="scan-launch__action">Iniciar escáner <Icon name="arrow" size={17} /></span></button>}

          <form onSubmit={submit} className="operation-form">
            <div className="operation-form__divider"><span>o introduce el código manualmente</span></div>
            <label htmlFor="cashier-token">Código {mode === "visit" ? "de visita" : "de canje"}</label>
            <input id="cashier-token" autoComplete="off" autoCapitalize="none" spellCheck={false} value={token} onChange={event => setToken(event.target.value)} placeholder="Pega o escribe el código aquí" required />
            {token && <p className="operation-form__hint"><Icon name="check" size={15} /> Código listo para revisar. Escanear no confirma la operación.</p>}
            <div className="operation-form__confirm"><span className="eyebrow">Paso 02 · Confirmar</span><button type="submit" className="button button--primary button--wide" disabled={busy || !!scanPurpose || (mode === "visit" && !config)}>{busy ? "Procesando…" : mode === "visit" ? "Confirmar compra y acreditar sello" : "Confirmar canje"} <Icon name="arrow" size={17} /></button></div>
          </form>
        </section>
      </div>

      <aside className="cashier-aside" aria-label="Información de la operación">
        <section className="purchase-info-card"><span className="eyebrow">{config?.program_name ?? "Compra de demostración"}</span>{config ? <><h2>{config.product_name}</h2><div className="purchase-info-card__price">{cop(config.purchase_total)}</div><p>Importe ficticio · no se realiza ningún cobro</p><div className="purchase-info-card__rule"><span>Sellos por compra</span><strong>{config.stamps_per_purchase}</strong></div><div className="purchase-info-card__rule"><span>Compra mínima</span><strong>{cop(config.minimum_purchase)}</strong></div><small>{config.payment_label}</small></> : <p>La configuración aparecerá al conectarse con la API.</p>}</section>
        <div className="cashier-guidance"><Icon name="insight" size={21} /><div><strong>Primero verifica, luego confirma.</strong><p>El escaneo solo carga el código. La compra o el canje se realiza al pulsar el botón de confirmación.</p></div></div>
      </aside>
    </div>

    {message && <div className="notice notice--success" role="status"><Icon name="check" /><div><strong>Operación verificada</strong><p>{message}</p></div></div>}
    {(purchase || redemption) && <section className="receipt-card" aria-label="Comprobante de la operación" role="status"><div className="receipt-card__top"><span className="icon-tile icon-tile--gold"><Icon name="check" size={23} /></span><div><span className="eyebrow">Comprobante</span><h2>{purchase ? "Visita registrada" : "Recompensa canjeada"}</h2></div></div><div className="receipt-card__details">
      <div><span>Cliente</span><strong>{purchase?.display_name ?? redemption?.display_name}</strong></div>
      {purchase ? <><div><span>Compra ficticia</span><strong>{cop(purchase.purchase_total)}</strong></div><div><span>Sellos acreditados</span><strong>+{purchase.stamps_awarded}</strong></div></> : <><div><span>Recompensa</span><strong>{redemption?.reward_name}</strong></div><div><span>Sellos consumidos</span><strong>−{redemption?.stamps_spent}</strong></div></>}
      <div><span>Saldo restante</span><strong>{purchase?.balance ?? redemption?.balance} sellos</strong></div>
    </div><small>Referencia: {(purchase?.purchase_id ?? redemption?.redemption_id ?? "").slice(0, 8)}</small></section>}
  </main>;
}
