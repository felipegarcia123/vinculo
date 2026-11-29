"use client";

import { useEffect, useState } from "react";
import { api, type LoyaltyAnalytics } from "@/lib/api";
import { VinculoBrand } from "@/components/VinculoBrand";

export default function LoyaltyOwnerPage() {
  const [metrics, setMetrics] = useState<LoyaltyAnalytics | null>(null);
  const [explanation, setExplanation] = useState("");
  const [mode, setMode] = useState("");
  const [loading, setLoading] = useState(true);
  const [explaining, setExplaining] = useState(false);
  const [error, setError] = useState("");
  async function load() {
    setLoading(true);
    try { setMetrics(await api.loyaltyAnalytics()); setExplanation(""); setError(""); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible cargar el dashboard"); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);
  async function explain(withLlm: boolean) {
    setExplaining(true); setError("");
    try { const result = await api.explainLoyaltyInsights(withLlm); setExplanation(result.explanation); setMode(result.mode === "llm" ? "Explicación con LLM" : "Explicación determinista"); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible explicar los hallazgos"); }
    finally { setExplaining(false); }
  }
  return <main className="loyalty-home loyalty-dashboard">
    <header className="loyalty-brand-heading"><VinculoBrand compact /><p>Conecta con tus clientes. Premia su fidelidad.</p></header>
    <p className="auth-eyebrow">Fidelización · solo propietario</p><h1>Visitas y lealtad</h1>
    {error && <p className="loyalty-feedback loyalty-feedback--error" role="alert">{error}</p>}
    {loading && <p className="loyalty-feedback" role="status">Cargando métricas…</p>}
    {!loading && !metrics && <button type="button" onClick={() => void load()}>Reintentar métricas</button>}
    {metrics && <>
      <p>Datos calculados al {new Date(metrics.as_of).toLocaleString("es-CO")}. Inactividad: {metrics.inactive_days} días.</p>
      <div className="loyalty-kpis">
        <article><strong>{metrics.members_active}</strong><span>miembros activos</span></article>
        <article><strong>{metrics.visits_last_30_days}</strong><span>visitas últimos 30 días</span></article>
        <article><strong>{metrics.stamps_earned_last_30_days}</strong><span>sellos acreditados en 30 días</span></article>
        <article><strong>{metrics.redemptions_last_30_days}</strong><span>canjes en 30 días</span></article>
      </div>
      <section><h2>Clientes inactivos</h2>{metrics.inactive_members.length ? <ul>{metrics.inactive_members.map(member => <li key={member.member_id}>{member.display_name} · {member.never_visited ? "sin visitas registradas" : `${member.days_inactive} días sin visita`}</li>)}</ul> : <p>No hay miembros inactivos según esta regla.</p>}</section>
      <section><h2>Ruptura de patrón habitual</h2>{metrics.pattern_breaks.length ? <ul>{metrics.pattern_breaks.map(member => <li key={member.member_id}>{member.display_name} · intervalo usual {member.usual_interval_days} días · última visita hace {member.days_since_visit} días</li>)}</ul> : <p>No se detectaron rupturas. Se requieren al menos tres visitas por cliente; {metrics.members_without_pattern_data} miembros aún no tienen historial suficiente.</p>}</section>
      <section><h2>Propuestas de campaña</h2><p>Son recomendaciones calculadas con los datos actuales. No se guardan ni se envían promociones.</p><ul>{metrics.campaign_drafts.map(item => <li key={item.id}><strong>{item.label}</strong><p>{item.basis}</p><p>{item.suggestion}</p>{item.message && <blockquote>{item.message}</blockquote>}<span className="loyalty-draft">PROPUESTA</span></li>)}</ul></section>
      <section><h2>Explicar hallazgos</h2><button disabled={explaining} onClick={() => void explain(false)}>{explaining ? "Preparando explicación…" : "Explicar con reglas"}</button> <button disabled={explaining || !metrics.llm_available} onClick={() => void explain(true)}>Usar LLM opcional</button><p>{metrics.llm_available ? "Proveedor configurado; la llamada solo ocurre al solicitarla." : "LLM desactivado o sin credenciales: se usa explicación determinista."}</p>{explanation && <div aria-live="polite"><strong>{mode}</strong><p>{explanation}</p></div>}</section>
      <button onClick={() => void load()}>Actualizar métricas</button>
    </>}
  </main>;
}
