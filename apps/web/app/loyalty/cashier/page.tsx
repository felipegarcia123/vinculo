"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, type LoyaltyDemoCashierConfig, type LoyaltyDemoPurchase, type LoyaltyRedemptionResult } from "@/lib/api";
import { QrCameraScanner } from "@/components/QrCameraScanner";

type ScanPurpose = "visit" | "redemption";

export default function VinculoDemoCashierPage() {
  const [config, setConfig] = useState<LoyaltyDemoCashierConfig | null>(null);
  const [configLoading, setConfigLoading] = useState(true);
  const [visitToken, setVisitToken] = useState("");
  const [redemptionToken, setRedemptionToken] = useState("");
  const [purchase, setPurchase] = useState<LoyaltyDemoPurchase | null>(null);
  const [redemption, setRedemption] = useState<LoyaltyRedemptionResult | null>(null);
  const [scanPurpose, setScanPurpose] = useState<ScanPurpose | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);

  const loadConfig = useCallback(async () => {
    setConfigLoading(true);
    try { setConfig(await api.loyaltyDemoCashierConfig()); setError(""); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible cargar la caja ficticia"); }
    finally { setConfigLoading(false); }
  }, []);
  useEffect(() => { void loadConfig(); }, [loadConfig]);

  const closeScanner = useCallback(() => setScanPurpose(null), []);
  const handleScan = useCallback((token: string, purpose: ScanPurpose) => {
    if (purpose === "visit") setVisitToken(token);
    else setRedemptionToken(token);
    setPurchase(null);
    setRedemption(null);
    setError("");
    setMessage("QR leído. Revisa el código y confirma la operación en el formulario.");
    setScanPurpose(null);
  }, []);

  async function simulatePurchase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true); setError(""); setMessage(""); setPurchase(null); setRedemption(null); closeScanner();
    try {
      const result = await api.loyaltyDemoPurchase(visitToken.trim());
      setPurchase(result);
      setMessage(result.already_processed ? "Este QR ya se había procesado; no se agregó otro sello." : "Compra ficticia completada. El sello ya aparece en la cartilla.");
      setVisitToken("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible procesar la compra ficticia"); }
    finally { busyRef.current = false; setBusy(false); }
  }

  async function validateRedemption(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true); setError(""); setMessage(""); setPurchase(null); setRedemption(null); closeScanner();
    try {
      const result = await api.consumeLoyaltyRedemption(redemptionToken.trim());
      setRedemption(result);
      setMessage(result.already_consumed ? `Canje ya validado: ${result.reward_name}. No se descontaron sellos otra vez.` : `Canje validado: ${result.reward_name}. Saldo restante: ${result.balance} sellos.`);
      setRedemptionToken("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible validar el canje"); }
    finally { busyRef.current = false; setBusy(false); }
  }

  return <main className="loyalty-home vinculo-demo-cashier">
    <p className="loyalty-eyebrow">Caja de demostración</p>
    <h1>Registra una compra ficticia</h1>
    <p className="vinculo-demo-intro">Valida el QR del cliente y simula una compra elegible. No se mueve dinero ni se contactan servicios externos.</p>
    {configLoading && <p className="loyalty-feedback" role="status">Cargando configuración de la caja…</p>}
    {!configLoading && !config && <button type="button" onClick={() => void loadConfig()}>Reintentar carga</button>}
    {config && <section className="vinculo-demo-product" aria-label="Compra simulada">
      <span>Artículo de prueba</span><strong>{config.product_name}</strong>
      <p>${Number(config.purchase_total).toLocaleString("es-CO")} COP · {config.stamps_per_purchase} sello por compra · mínimo ${Number(config.minimum_purchase).toLocaleString("es-CO")} COP</p>
      <small>{config.payment_label}</small>
    </section>}
    {scanPurpose && <QrCameraScanner purpose={scanPurpose} onScan={handleScan} onClose={closeScanner} />}
    <form onSubmit={simulatePurchase} className="vinculo-demo-form">
      <label htmlFor="vinculo-demo-visit-qr">QR temporal de visita</label>
      <div className="vinculo-demo-input-row"><input id="vinculo-demo-visit-qr" autoComplete="off" value={visitToken} onChange={event => setVisitToken(event.target.value)} placeholder="Escanea o introduce el código del cliente" required />
        <button type="button" className="vinculo-demo-secondary-button" disabled={busy || scanPurpose !== null} onClick={() => setScanPurpose("visit")}>Escanear QR</button></div>
      <button type="submit" disabled={busy || scanPurpose !== null || !config}>{busy ? "Procesando…" : "Simular compra y acreditar sello"}</button>
    </form>
    <form onSubmit={validateRedemption} className="vinculo-demo-form vinculo-demo-form--secondary">
      <label htmlFor="vinculo-demo-redemption-qr">QR de canje</label>
      <div className="vinculo-demo-input-row"><input id="vinculo-demo-redemption-qr" autoComplete="off" value={redemptionToken} onChange={event => setRedemptionToken(event.target.value)} placeholder="Escanea o introduce el código del premio" required />
        <button type="button" className="vinculo-demo-secondary-button" disabled={busy || scanPurpose !== null} onClick={() => setScanPurpose("redemption")}>Escanear QR</button></div>
      <button type="submit" className="vinculo-demo-secondary-button" disabled={busy || scanPurpose !== null}>Validar canje</button>
    </form>
    {error && <p className="loyalty-feedback loyalty-feedback--error" role="alert">{error}</p>}
    {message && <p className="loyalty-feedback loyalty-feedback--success" role="status">{message}</p>}
    {purchase && <section className="vinculo-demo-receipt" aria-label="Compra ficticia registrada">
      <h2>Compra simulada</h2>
      <p>Cliente: {purchase.display_name}</p>
      <p>Total ficticio: ${Number(purchase.purchase_total).toLocaleString("es-CO")} COP</p>
      <p>Sellos acreditados: {purchase.stamps_awarded}</p>
      <p>Saldo de sellos: {purchase.balance}</p>
      <small>Referencia de prueba: {purchase.purchase_id.slice(0, 8)}</small>
    </section>}
    {redemption && <section className="vinculo-demo-receipt" aria-label="Canje confirmado" role="status">
      <h2>{redemption.already_consumed ? "Canje previamente validado" : "Canje completado"}</h2>
      <p>Cliente: {redemption.display_name}</p>
      <p>Recompensa: {redemption.reward_name}</p>
      <p>Sellos consumidos: {redemption.stamps_spent}</p>
      <p>Saldo restante: {redemption.balance} sellos</p>
      <small>Referencia: {redemption.redemption_id.slice(0, 8)}</small>
    </section>}
  </main>;
}
