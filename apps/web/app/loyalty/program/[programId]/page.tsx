"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { QRCodeSVG } from "qrcode.react";
import { api, type LoyaltyAccount, type LoyaltyQr } from "@/lib/api";
import { EmptyState, Icon, PageSkeleton, SectionTitle } from "@/components/ProductUI";

const money = (value: number) => new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 }).format(value);
const when = (value: string) => new Intl.DateTimeFormat("es-CO", { day: "numeric", month: "short", year: "numeric" }).format(new Date(value));

export default function LoyaltyHomePage() {
  const { programId } = useParams<{ programId: string }>();
  const [account, setAccount] = useState<LoyaltyAccount | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [qr, setQr] = useState<LoyaltyQr | null>(null);
  const [qrRewardId, setQrRewardId] = useState<string | undefined>();
  const [seconds, setSeconds] = useState(0);
  const [busy, setBusy] = useState(false);
  const refreshing = useRef(false);

  const refresh = useCallback(async () => {
    if (refreshing.current) return;
    refreshing.current = true;
    try { setAccount(await api.loyaltyAccount(programId)); setError(""); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible cargar la cartilla."); }
    finally { refreshing.current = false; setLoading(false); }
  }, [programId]);

  useEffect(() => {
    void refresh();
    const poll = window.setInterval(() => { if (document.visibilityState === "visible") void refresh(); }, 5000);
    const onVisible = () => { if (document.visibilityState === "visible") void refresh(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => { window.clearInterval(poll); document.removeEventListener("visibilitychange", onVisible); };
  }, [refresh]);

  useEffect(() => {
    if (!qr) return;
    const tick = () => setSeconds(Math.max(0, Math.ceil((Date.parse(qr.expires_at) - Date.now()) / 1000)));
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [qr]);

  async function issue(purpose: "visit" | "redemption", reward_id?: string) {
    if (busy) return;
    setBusy(true); setError("");
    try {
      setQr(await api.issueProgramQr(programId, { purpose, ...(reward_id ? { reward_id } : {}) }));
      setQrRewardId(purpose === "redemption" ? reward_id : undefined);
    }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible generar el QR."); }
    finally { setBusy(false); }
  }

  function retry() {
    setError("");
    if (!account) setLoading(true);
    void refresh();
  }

  const firstName = account?.display_name.trim().split(/\s+/)[0] || "bienvenido";
  const threshold = Math.max(0, account?.reward_stamps ?? 0);
  const filled = Math.min(Math.max(0, account?.balance ?? 0), threshold);
  const nextReward = account?.rewards.find(reward => reward.available);
  const activity = account ? [
    ...account.visits.map(visit => ({ id: `visit-${visit.id}`, date: visit.created_at, kind: "visit" as const, name: "Compra registrada", detail: money(visit.purchase_total), stamps: visit.stamps })),
    ...account.redemptions.map(redemption => ({ id: `redemption-${redemption.id}`, date: redemption.created_at, kind: "redemption" as const, name: redemption.reward_name, detail: "Recompensa canjeada", stamps: redemption.stamps_spent })),
  ].sort((a, b) => Date.parse(b.date) - Date.parse(a.date)) : [];

  return <main className="product-page customer-page">
    <Link href="/loyalty" className="back-link">← Todos los comercios</Link>
    <div className="page-intro">
      <div><span className="eyebrow">{account?.merchant_name ?? "Mi espacio de fidelidad"}</span><h1>Hola, {firstName}<span className="heading-period">.</span></h1><p>Tu próxima recompensa comienza con cada visita.</p></div>
      {account && <span className="status-pill"><span className="status-dot" /> Cartilla activa</span>}
    </div>

    <nav className="product-subnav" aria-label="Secciones de tu cartilla">
      <a href="#cartilla">Mi cartilla</a><a href="#premios">Recompensas</a><a href="#actividad">Actividad</a>
    </nav>

    {loading && !account && <PageSkeleton />}
    {error && <div className="notice notice--error" role="alert"><Icon name="refresh" /><div><strong>Hubo un problema al actualizar tu cartilla</strong><p>{error}{account ? " Puedes seguir viendo los últimos datos disponibles." : ""}</p></div><button type="button" className="text-button" onClick={retry}>Reintentar</button></div>}

    {account && <>
      <div className="customer-top-grid">
        <section id="cartilla" className="stamp-card" aria-label="Tu cartilla digital">
          <div className="stamp-card__top"><span className="stamp-card__label"><Icon name="wallet" size={17} /> CARTILLA DIGITAL</span><span className="stamp-card__emblem" aria-hidden="true">V</span></div>
          <div className="stamp-card__copy"><span>Programa de fidelidad</span><h2>{account.program}</h2><p>{nextReward ? `Próxima recompensa: ${nextReward.name}` : "Sigue acumulando sellos con tus visitas."}</p></div>
          <div className="stamp-card__bottom">
            <div className="stamp-card__progress"><span><strong>{account.balance}</strong> / {threshold} sellos</span><span>{threshold && account.balance >= threshold ? "¡Meta alcanzada!" : `Faltan ${Math.max(0, threshold - account.balance)}`}</span></div>
            {threshold > 0 ? <div className="stamp-grid" aria-label={`${filled} de ${threshold} sellos completados`}>
              {Array.from({ length: threshold }, (_, index) => <span key={index} className={index < filled ? "stamp stamp--earned" : "stamp"} aria-label={index < filled ? `Sello ${index + 1} completado` : `Sello ${index + 1} pendiente`}><Icon name={index < filled ? "check" : "spark"} size={18} /></span>)}
            </div> : <p className="stamp-card__missing">El programa aún no tiene una meta de sellos configurada.</p>}
            <div className="stamp-card__footer"><span>VÍNCULO <span aria-hidden="true">•</span> RECOMPENSAS</span><Icon name="spark" size={19} /></div>
          </div>
        </section>

        <section className="qr-action-card" aria-label="Tu código de visita">
          <div className="qr-action-card__intro"><span className="icon-tile icon-tile--green"><Icon name="qr" size={24} /></span><span className="eyebrow">Tu acceso en caja</span><h2>Tu próximo sello está a un escaneo.</h2><p>Genera tu código y muéstralo al cajero al hacer una compra.</p></div>
          <button type="button" className="button button--primary button--wide" disabled={busy} onClick={() => void issue("visit")}><Icon name="qr" />{busy ? "Preparando código…" : "Mostrar QR de visita"}<Icon name="arrow" size={17} /></button>
          <span className="qr-action-card__note"><Icon name="clock" size={15} /> Código temporal para proteger tu cartilla</span>
        </section>
      </div>

      {qr && <section className="qr-display" aria-label={qr.purpose === "visit" ? "QR de visita" : "QR de canje"}>
        <div className="qr-display__copy"><span className="eyebrow">{qr.purpose === "visit" ? "Código de visita" : "Código de recompensa"}</span><h2>{qr.purpose === "visit" ? "Muestra este QR en caja" : `Canjea: ${qr.reward_name}`}</h2><p>{qr.purpose === "visit" ? "El cajero lo leerá para registrar tu compra y acreditar tus sellos." : "Pide al cajero que lo valide para completar el canje."}</p>
          <span className={seconds > 0 ? "qr-display__timer" : "qr-display__timer qr-display__timer--expired"}><Icon name="clock" size={17} />{seconds > 0 ? `Vence en ${seconds} s` : "Este QR venció"}</span>
          {seconds === 0 && <button type="button" className="button button--secondary" disabled={busy} onClick={() => void issue(qr.purpose, qrRewardId)}><Icon name="refresh" size={17} /> Generar otro QR</button>}
        </div>
        <div className={seconds > 0 ? "qr-display__code" : "qr-display__code qr-display__code--expired"}>{seconds > 0 && <QRCodeSVG value={qr.token} size={210} level="M" marginSize={4} title="QR temporal de fidelización" />}<details><summary>Mostrar código manual</summary><code>{qr.token}</code></details></div>
      </section>}

      <section id="premios" className="product-section">
        <SectionTitle eyebrow="Lo que viene" title="Tus recompensas" />
        {account.rewards.length ? <div className="reward-grid">{account.rewards.map(reward => {
          const ready = reward.available && account.balance >= reward.stamps_cost;
          return <article className={ready ? "reward-card reward-card--ready" : "reward-card"} key={reward.id}>
            <div className="reward-card__icon"><Icon name="gift" size={25} /></div>
            <span className={ready ? "reward-card__status reward-card__status--ready" : "reward-card__status"}>{!reward.available ? "No disponible" : ready ? "Lista para canjear" : "Sigue acumulando"}</span>
            <h3>{reward.name}</h3><p>{reward.stamps_cost} sellos para canjear</p>
            {ready ? <button type="button" className="button button--secondary" disabled={busy} onClick={() => void issue("redemption", reward.id)}>Generar QR de canje <Icon name="arrow" size={17} /></button> : <span className="reward-card__remaining">{reward.available ? `Te faltan ${reward.stamps_cost - account.balance} sellos` : "Disponible próximamente"}</span>}
          </article>;
        })}</div> : <EmptyState icon="gift" title="Todavía no hay recompensas" description="Cuando tu programa publique una recompensa, la verás aquí." />}
      </section>

      <section id="actividad" className="product-section">
        <SectionTitle eyebrow="Tus movimientos" title="Actividad reciente" />
        {activity.length ? <div className="activity-list">{activity.map(item => <article className="activity-row" key={item.id}>
          <span className={item.kind === "visit" ? "activity-row__icon" : "activity-row__icon activity-row__icon--gift"}><Icon name={item.kind === "visit" ? "wallet" : "gift"} size={19} /></span>
          <div className="activity-row__main"><strong>{item.name}</strong><span>{when(item.date)} · {item.detail}</span></div>
          <span className={item.kind === "visit" ? "activity-row__stamps" : "activity-row__stamps activity-row__stamps--spent"}>{item.kind === "visit" ? "+" : "−"}{item.stamps} {item.stamps === 1 ? "sello" : "sellos"}</span>
        </article>)}</div> : <EmptyState icon="history" title="Tu historia empieza aquí" description="Tus compras y canjes aparecerán cuando realices tu primera visita." />}
      </section>
    </>}
  </main>;
}
