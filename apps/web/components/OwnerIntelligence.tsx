"use client";

import { useEffect, useMemo, useState } from "react";
import { api, type IntelligenceCard, type IntelligenceSignal, type LoyaltyIntelligence, type OwnerMember, type StaffContext } from "@/lib/api";
import { distribution, filterIntelligenceCards, lifecycleLabels, lifecycleOrder, opportunityLabels, opportunityOrder, signalLabels, signalOrder } from "@/lib/intelligence-view.mjs";
import { EmptyState, Icon, PageSkeleton } from "@/components/ProductUI";

const count = (value: number) => new Intl.NumberFormat("es-CO").format(value);
const label = (names: Record<string, string>, key: string) => names[key] ?? "Señal por revisar";
const signalNames: Record<string, string> = signalLabels;
const opportunityNames: Record<string, string> = opportunityLabels;
const lifeNames: Record<string, string> = lifecycleLabels;

const evidenceNames: Record<string, string> = {
  ready: "Evidencia temporal suficiente", no_visits: "Aún sin visitas",
  short_membership: "Inscripción reciente", insufficient_visit_days: "Pocas fechas de visita",
  no_prior_activity: "Sin periodos previos comparables",
};
const referenceNames: Record<string, string> = {
  individual: "Ritmo de esta cartilla", merchant: "Referencia del comercio",
  sector: "Referencia del sector", none: "Sin referencia disponible",
};

function indicatorText(key: string, value: number | string | null): string | null {
  if (value === null) return null;
  const labels: Record<string, string> = {
    inactivity_ratio: "Tiempo desde la última visita", recency_days: "Días desde la última visita",
    longest_interval_days: "Pausa histórica más larga", longest_interval_ratio: "Pausa histórica relativa",
    last_interval_days: "Último intervalo completado", last_interval_ratio: "Último intervalo relativo",
    frequency_ratio_30_days: "Frecuencia reciente relativa", visits_0_30_days: "Visitas en últimos 30 días",
    visits_30_60_days: "Visitas entre 30 y 60 días", visits_60_90_days: "Visitas entre 60 y 90 días",
  };
  if (key === "direction") return `Dirección observada: ${value === "decrease" ? "menor frecuencia" : value === "increase" ? "mayor frecuencia" : "intervalo más largo"}`;
  if (!(key in labels)) return null;
  const formatted = typeof value === "number" ? count(value) : value;
  const suffix = key.endsWith("_ratio") || key === "frequency_ratio_30_days" ? "×" : key.endsWith("_days") && !key.startsWith("visits_") ? " días" : "";
  return `${labels[key]}: ${formatted}${suffix}`;
}

function SignalDetails({ signal }: { signal: IntelligenceSignal }) {
  const indicators = Object.entries(signal.indicators).map(([key, value]) => indicatorText(key, value)).filter((item): item is string => Boolean(item));
  return <details className="intel-signal"><summary><span className="intel-signal__mark" /><strong>{label(signalNames, signal.code)}</strong><span>Ver motivo</span></summary><div className="intel-signal__body"><p>{signal.reason}</p><ul>{indicators.map(item => <li key={item}>{item}</li>)}</ul><small>{referenceNames[signal.reference.source] ?? "Referencia no disponible"}{signal.reference.days ? ` · ${count(signal.reference.days)} días` : ""} · {signal.evidence.sufficient ? "Evidencia suficiente" : "Evidencia limitada"}</small></div></details>;
}

function Card({ card, memberName, programName }: { card: IntelligenceCard; memberName?: string; programName?: string }) {
  return <article className="intel-card"><div className="intel-card__head"><div><span className="eyebrow">{programName ?? "Programa de fidelización"}</span><h4>{memberName ?? `Cartilla ${card.member_id.slice(0, 8)}`}</h4></div><span className="intel-stage">{label(lifeNames, card.lifecycle)}</span></div>
    <div className="intel-card__content"><div><span className="intel-card__label">Señales observadas</span>{card.signals.length ? card.signals.map(signal => <SignalDetails key={signal.code} signal={signal} />) : <p className="intel-card__muted">{card.evidence.sufficient ? "Sin cambios destacados en este momento." : evidenceNames[card.evidence.temporal_status] ?? "Aún no hay evidencia suficiente para comparar su ritmo."}</p>}</div>
      <div className="intel-card__actions"><span className="intel-card__label">Oportunidades sugeridas</span>{card.opportunities.length ? card.opportunities.map(item => <div className="intel-opportunity" key={item.code}><Icon name="spark" size={15} /><div><strong>{label(opportunityNames, item.code)}</strong><small>{item.reason}</small></div></div>) : <p className="intel-card__muted">No hay una recomendación específica para esta cartilla.</p>}</div></div>
  </article>;
}

function Bars({ counts, members, order, names, kind }: { counts: Record<string, number>; members: number; order: readonly string[]; names: Record<string, string>; kind: "signals" | "opportunities" }) {
  const rows = distribution(counts, members, order);
  return <div className="intel-bars">{rows.map(row => <div className="intel-bar" key={row.code}><div className="intel-bar__labels"><span>{label(names, row.code)}</span><strong>{count(row.count)}</strong></div><div className={`intel-bar__track ${kind === "opportunities" ? "intel-bar__track--gold" : ""}`} role="meter" aria-label={`${label(names, row.code)}: ${count(row.count)} de ${count(members)} cartillas`} aria-valuemin={0} aria-valuemax={members || 1} aria-valuenow={row.count}><span style={{ width: `${Math.min(100, row.percent)}%` }} /></div></div>)}</div>;
}

export function OwnerIntelligence({ members, programs, refreshKey }: { members: OwnerMember[]; programs: StaffContext["programs"]; refreshKey: number }) {
  const [data, setData] = useState<LoyaltyIntelligence | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [lifecycle, setLifecycle] = useState("");
  const [signal, setSignal] = useState("");
  const [opportunity, setOpportunity] = useState("");
  const [program, setProgram] = useState("");
  const [visible, setVisible] = useState(12);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api.loyaltyIntelligence().then(result => { if (alive) { setData(result); setError(""); } })
      .catch(cause => { if (alive) setError(cause instanceof Error ? cause.message : "No fue posible cargar la inteligencia comercial."); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [refreshKey, retry]);

  const filtered = useMemo(() => filterIntelligenceCards(data?.cards ?? [], { lifecycle, signal, opportunity, program }),
    [data, lifecycle, signal, opportunity, program]);
  const memberNames = useMemo(() => new Map(members.map(item => [item.member_id, item.display_name])), [members]);
  const programNames = useMemo(() => new Map(programs.map(item => [item.id, item.name])), [programs]);
  const setFilter = (setter: (value: string) => void, value: string) => { setter(value); setVisible(12); };
  const lifecycleRows = data ? distribution(data.merchant.lifecycle, data.merchant.members, lifecycleOrder) : [];
  const asOf = data ? new Intl.DateTimeFormat("es-CO", { dateStyle: "medium", timeStyle: "short" }).format(new Date(data.as_of)) : "";

  return <section id="inteligencia" className="intel-section" aria-labelledby="intel-title">
    <div className="intel-hero"><div><span className="intel-hero__eyebrow"><Icon name="insight" size={17} /> Inteligencia comercial</span><h2 id="intel-title">Entiende el ritmo de tus clientes.</h2><p>Señales observadas y oportunidades sugeridas a partir de visitas, sellos y canjes de tu comercio.</p></div><div className="intel-hero__aside"><strong>{data ? count(data.merchant.members) : "—"}</strong><span>cartillas analizadas</span>{data && <small>Actualizado {asOf}</small>}</div></div>
    {error && <div className="notice notice--error" role="alert"><Icon name="refresh" /><div><strong>No pudimos actualizar esta sección</strong><p>{error}{data ? " Se muestran los últimos datos disponibles." : ""}</p></div><button type="button" className="text-button" onClick={() => setRetry(value => value + 1)}>Reintentar</button></div>}
    {loading && !data && <PageSkeleton variant="dashboard" />}
    {data && <>
      {data.merchant.members === 0 ? <EmptyState icon="users" title="Aún no hay cartillas para analizar" description="Cuando los clientes se unan al programa, verás aquí su actividad y oportunidades." /> : <>
        {data.merchant.members < 5 && <div className="intel-small-sample"><Icon name="insight" size={18} /><p><strong>Primeras señales.</strong> Hay pocas cartillas; interpreta estos patrones con cautela mientras se registra más actividad.</p></div>}
        <div className="intel-kpis"><article><span>Con historial</span><strong>{count(data.merchant.lifecycle.established ?? 0)}</strong><small>Base individual de visitas</small></article><article><span>Invitar a volver</span><strong>{count(data.merchant.opportunities.customer_recovery ?? 0)}</strong><small>Retraso o inactividad actual</small></article><article><span>Primera visita pendiente</span><strong>{count(data.merchant.opportunities.first_visit_activation ?? 0)}</strong><small>Cartillas aún sin activar</small></article><article><span>Recompensa disponible</span><strong>{count(data.merchant.opportunities.reward_available ?? 0)}</strong><small>Saldo suficiente</small></article></div>
        <div className="intel-grid"><article className="intel-panel"><div className="intel-panel__head"><div><span className="eyebrow">Ciclo de vida</span><h3>Etapa de cada cartilla</h3></div><span>{count(data.merchant.members)} en total</span></div><div className="intel-distribution" role="img" aria-label={lifecycleRows.map(row => `${label(lifeNames, row.code)}: ${row.count}`).join(", ")}>{lifecycleRows.map(row => row.count > 0 && <span key={row.code} className={`intel-distribution__${row.code}`} style={{ width: `${row.percent}%` }} />)}</div><div className="intel-legend">{lifecycleRows.map(row => <div key={row.code}><span className={`intel-legend__dot intel-legend__dot--${row.code}`} /><span>{label(lifeNames, row.code)}</span><strong>{count(row.count)}</strong></div>)}</div><p className="intel-panel__note">Las etapas son excluyentes: cada cartilla aparece una sola vez.</p></article>
          <article className="intel-panel"><div className="intel-panel__head"><div><span className="eyebrow">Comportamiento</span><h3>Qué está ocurriendo</h3></div></div><Bars counts={data.merchant.signals} members={data.merchant.members} order={signalOrder} names={signalNames} kind="signals" /><p className="intel-panel__note">Una cartilla puede mostrar varias señales. Una pausa histórica no implica inactividad actual.</p></article></div>
        <article className="intel-panel intel-panel--opportunities"><div className="intel-panel__head"><div><span className="eyebrow">Oportunidades</span><h3>Dónde podrías actuar</h3></div><span>Recomendaciones, no campañas enviadas</span></div><Bars counts={data.merchant.opportunities} members={data.merchant.members} order={opportunityOrder} names={opportunityNames} kind="opportunities" /><p className="intel-panel__note">Las oportunidades se solapan: no sumes sus cifras para calcular clientes únicos. No se ejecuta ninguna acción automáticamente.</p></article>
        <div className="intel-list-head"><div><span className="eyebrow">Explorar cartillas</span><h3>Entiende cada señal</h3><p>Consulta el motivo, los datos utilizados y la evidencia disponible.</p></div><strong>{count(filtered.length)} {filtered.length === 1 ? "cartilla" : "cartillas"}</strong></div>
        <div className="intel-filters"><label>Etapa<select value={lifecycle} onChange={event => setFilter(setLifecycle, event.target.value)}><option value="">Todas</option>{lifecycleOrder.map(code => <option value={code} key={code}>{label(lifeNames, code)}</option>)}</select></label><label>Señal<select value={signal} onChange={event => setFilter(setSignal, event.target.value)}><option value="">Todas</option>{signalOrder.map(code => <option value={code} key={code}>{label(signalNames, code)}</option>)}</select></label><label>Oportunidad<select value={opportunity} onChange={event => setFilter(setOpportunity, event.target.value)}><option value="">Todas</option>{opportunityOrder.map(code => <option value={code} key={code}>{label(opportunityNames, code)}</option>)}</select></label>{data.programs.length > 1 && <label>Programa<select value={program} onChange={event => setFilter(setProgram, event.target.value)}><option value="">Todos</option>{data.programs.map(item => <option value={item.program_id} key={item.program_id}>{programNames.get(item.program_id) ?? `Programa ${item.program_id.slice(0, 8)}`}</option>)}</select></label>}</div>
        {filtered.length ? <><div className="intel-cards">{filtered.slice(0, visible).map(card => <Card key={card.member_id} card={card} memberName={memberNames.get(card.member_id)} programName={programNames.get(card.program_id)} />)}</div>{filtered.length > visible && <button type="button" className="button button--secondary intel-more" onClick={() => setVisible(value => value + 12)}>Mostrar más cartillas</button>}</> : <EmptyState icon="scan" title="No hay cartillas con estos filtros" description="Prueba otra combinación de etapa, señal u oportunidad." />}
      </>}
      <div className="intel-copilot"><span className="icon-tile icon-tile--gold"><Icon name="spark" size={21} /></span><div><span className="eyebrow">Próximamente</span><strong>AI Business Copilot</strong><p>Un espacio para conversar sobre las señales de tu comercio. Todavía no está habilitado.</p></div></div>
    </>}
  </section>;
}
