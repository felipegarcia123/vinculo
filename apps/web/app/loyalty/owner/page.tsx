"use client";

import { useEffect, useState } from "react";
import { api, type LoyaltyAnalytics, type OwnerMember, type StaffContext } from "@/lib/api";
import { EmptyState, Icon, PageSkeleton, SectionTitle, type IconName } from "@/components/ProductUI";
import { OwnerIntelligence } from "@/components/OwnerIntelligence";

const number = (value: number) => new Intl.NumberFormat("es-CO").format(value);
const date = (value: string) => new Intl.DateTimeFormat("es-CO", { day: "numeric", month: "long", year: "numeric" }).format(new Date(value));

function MetricCard({ icon, label, value, detail, accent = false }: { icon: IconName; label: string; value: number; detail: string; accent?: boolean }) {
  return <article className={accent ? "metric-card metric-card--accent" : "metric-card"}><div className="metric-card__top"><span>{label}</span><Icon name={icon} size={20} /></div><strong>{number(value)}</strong><small>{detail}</small></article>;
}

export default function LoyaltyOwnerPage() {
  const [metrics, setMetrics] = useState<LoyaltyAnalytics | null>(null);
  const [context, setContext] = useState<StaffContext | null>(null);
  const [members, setMembers] = useState<OwnerMember[]>([]);
  const [explanation, setExplanation] = useState("");
  const [mode, setMode] = useState("");
  const [loading, setLoading] = useState(true);
  const [explaining, setExplaining] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

  async function load() {
    setLoading(true);
    try {
      const [nextMetrics, nextContext, nextMembers] = await Promise.all([
        api.loyaltyAnalytics(), api.ownerContext(), api.ownerMembers(),
      ]);
      setMetrics(nextMetrics); setContext(nextContext); setMembers(nextMembers);
      setExplanation(""); setError(""); setRefreshKey(value => value + 1);
    }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible cargar el panel."); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);

  async function explain(withLlm: boolean) {
    setExplaining(true); setError("");
    try {
      const result = await api.explainLoyaltyInsights(withLlm);
      setExplanation(result.explanation);
      setMode(result.mode === "llm" ? "Explicación asistida" : "Explicación basada en reglas");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible explicar los hallazgos."); }
    finally { setExplaining(false); }
  }

  const maxActivity = Math.max(1, metrics?.visits_last_30_days ?? 0, metrics?.redemptions_last_30_days ?? 0);

  return <main className="owner-shell">
    <aside className="owner-sidebar" aria-label="Navegación del panel"><div className="owner-sidebar__identity"><span className="eyebrow">Tu comercio</span><strong>{context?.merchant_name ?? "Fidelización"}</strong><small>{context?.branch_name ?? context?.sector ?? "Programa activo"}</small></div><nav><a href="#resumen"><Icon name="trend" size={18} /> Resumen</a><a href="#inteligencia"><Icon name="insight" size={18} /> Inteligencia</a><a href="#programa"><Icon name="gift" size={18} /> Programa</a><a href="#actividad"><Icon name="history" size={18} /> Actividad</a><a href="#clientes"><Icon name="users" size={18} /> Clientes</a><a href="#propuestas"><Icon name="spark" size={18} /> Propuestas</a></nav><div className="owner-sidebar__footer"><Icon name="insight" size={18} /><span>Decisiones con los datos de tu comercio</span></div></aside>

    <div className="owner-content">
      <div className="page-intro owner-intro"><div><span className="eyebrow">{context?.merchant_name ?? "Vista general"} · propietario</span><h1>Tu programa, en perspectiva<span className="heading-period">.</span></h1><p>Una lectura clara de la actividad y las oportunidades de fidelización de tu comercio.</p></div><button type="button" className="button button--secondary" disabled={loading} onClick={() => void load()}><Icon name="refresh" size={17} /> Actualizar datos</button></div>
      <nav className="owner-mobile-nav" aria-label="Secciones del panel"><a href="#resumen">Resumen</a><a href="#inteligencia">Inteligencia</a><a href="#programa">Programa</a><a href="#actividad">Actividad</a><a href="#clientes">Clientes</a><a href="#propuestas">Propuestas</a></nav>

      {error && <div className="notice notice--error" role="alert"><Icon name="refresh" /><div><strong>No pudimos actualizar el panel</strong><p>{error}{metrics ? " Mostramos los últimos datos disponibles." : ""}</p></div><button type="button" className="text-button" onClick={() => void load()}>Reintentar</button></div>}
      {loading && !metrics && <PageSkeleton variant="dashboard" />}

      {metrics && <>
        <section id="resumen" className="owner-overview"><div className="owner-overview__heading"><div><span className="eyebrow">Indicadores principales</span><h2>Resumen del programa</h2></div><span className="owner-overview__date">Actualizado el {date(metrics.as_of)}</span></div>
          <div className="metric-grid"><MetricCard icon="users" label="Miembros activos" value={metrics.members_active} detail="Inscritos activos" accent /><MetricCard icon="history" label="Visitas" value={metrics.visits_last_30_days} detail="Últimos 30 días" /><MetricCard icon="spark" label="Sellos acreditados" value={metrics.stamps_earned_last_30_days} detail="Últimos 30 días" /><MetricCard icon="gift" label="Canjes" value={metrics.redemptions_last_30_days} detail="Últimos 30 días" /></div>
        </section>

        <OwnerIntelligence members={members} programs={context?.programs ?? []} refreshKey={refreshKey} />

        <section id="programa" className="owner-program-section"><SectionTitle eyebrow="Configuración actual" title="Programa de fidelización" />
          {context?.programs.length ? <div className="owner-program-grid">{context.programs.map(program => <article className="owner-program-card" key={program.id}><span className="icon-tile icon-tile--gold"><Icon name="gift" size={24} /></span><div><h3>{program.name}</h3><p>Código {program.code} · {program.stamps_per_purchase} {program.stamps_per_purchase === 1 ? "sello" : "sellos"} por compra elegible · meta de {program.reward_stamps} sellos</p></div></article>)}</div> : <EmptyState icon="gift" title="Sin programa activo" description="El programa aparecerá aquí cuando Vínculo lo habilite para tu comercio." />}
        </section>

        <div className="owner-main-grid">
          <section id="actividad" className="owner-panel activity-panel"><SectionTitle eyebrow="Movimiento" title="Actividad del programa" /><p>Comparación de operaciones registradas durante los últimos 30 días.</p>
            <div className="activity-bars" role="img" aria-label={`${metrics.visits_last_30_days} visitas y ${metrics.redemptions_last_30_days} canjes en los últimos 30 días`}>
              <div className="activity-bars__row"><div><span>Visitas</span><strong>{number(metrics.visits_last_30_days)}</strong></div><span className="activity-bars__track"><span style={{ width: `${metrics.visits_last_30_days / maxActivity * 100}%` }} /></span></div>
              <div className="activity-bars__row"><div><span>Canjes</span><strong>{number(metrics.redemptions_last_30_days)}</strong></div><span className="activity-bars__track activity-bars__track--gold"><span style={{ width: `${metrics.redemptions_last_30_days / maxActivity * 100}%` }} /></span></div>
            </div>
            <div className="activity-panel__foot"><span className="icon-tile icon-tile--gold"><Icon name="spark" size={20} /></span><p><strong>{number(metrics.stamps_earned_last_30_days)} sellos</strong> acreditados en el mismo periodo.</p></div>
          </section>

          <section id="clientes" className="owner-panel signals-panel"><SectionTitle eyebrow="Para observar" title="Señales de clientes" /><div className="signal-list"><div><span className="signal-list__icon"><Icon name="clock" size={19} /></span><span>Clientes inactivos<small>Según regla de {metrics.inactive_days} días</small></span><strong>{number(metrics.inactive_members.length)}</strong></div><div><span className="signal-list__icon"><Icon name="trend" size={19} /></span><span>Cambios de patrón<small>Intervalos de visita habituales</small></span><strong>{number(metrics.pattern_breaks.length)}</strong></div><div><span className="signal-list__icon"><Icon name="users" size={19} /></span><span>Sin historial suficiente<small>Aún sin patrón identificable</small></span><strong>{number(metrics.members_without_pattern_data)}</strong></div></div></section>
        </div>

        <section className="product-section owner-members-section"><SectionTitle eyebrow="Tu comunidad" title="Clientes inscritos" />
          {members.length ? <div className="owner-member-list">{members.map(member => <div className="owner-member-row" key={member.member_id}><span className="customer-signal__avatar">{member.display_name.slice(0, 1).toLocaleUpperCase("es-CO")}</span><div><strong>{member.display_name}</strong><small>{member.program_name}</small></div><span>{member.balance} sellos</span></div>)}</div> : <EmptyState icon="users" title="Aún no hay clientes inscritos" description="Cuando alguien se una al programa, aparecerá aquí." />}
        </section>

        <div className="owner-main-grid owner-main-grid--details">
          <section className="owner-panel customer-signals"><SectionTitle eyebrow="Seguimiento" title="Clientes a revisar" />{metrics.inactive_members.length || metrics.pattern_breaks.length ? <div className="customer-signals__list">{metrics.inactive_members.map(member => <div className="customer-signal" key={`inactive-${member.member_id}`}><span className="customer-signal__avatar">{member.display_name.slice(0, 1).toLocaleUpperCase("es-CO")}</span><div><strong>{member.display_name}</strong><small>{member.never_visited ? "Sin visitas registradas" : `${member.days_inactive} días sin visita`}</small></div><span className="signal-tag">Inactivo</span></div>)}{metrics.pattern_breaks.map(member => <div className="customer-signal" key={`pattern-${member.member_id}`}><span className="customer-signal__avatar">{member.display_name.slice(0, 1).toLocaleUpperCase("es-CO")}</span><div><strong>{member.display_name}</strong><small>Última visita hace {member.days_since_visit} días · ritmo usual: {member.usual_interval_days} días</small></div><span className="signal-tag">Ritmo</span></div>)}</div> : <EmptyState icon="users" title="Sin alertas por ahora" description="No hay clientes inactivos ni cambios de patrón según las reglas actuales." />}</section>
          <section className="owner-panel explanation-panel"><SectionTitle eyebrow="Lectura del programa" title="Comprende estos datos" /><p>Solicita una explicación de los indicadores calculados. Las reglas están disponibles sin activar IA.</p><button type="button" className="button button--primary" disabled={explaining} onClick={() => void explain(false)}><Icon name="insight" size={18} />{explaining ? "Preparando…" : "Explicar con reglas"}</button>{metrics.llm_available && <button type="button" className="button button--quiet" disabled={explaining} onClick={() => void explain(true)}>Usar IA opcional</button>}{!metrics.llm_available && <small>La explicación con IA no está habilitada en este entorno.</small>}{explanation && <div className="explanation-result" aria-live="polite"><strong>{mode}</strong><p>{explanation}</p></div>}</section>
        </div>

        <section id="propuestas" className="product-section owner-proposals"><SectionTitle eyebrow="Ideas para actuar" title="Propuestas de campaña" /><p className="owner-proposals__intro">Son recomendaciones generadas a partir de los datos actuales. No se guardan ni se envían campañas.</p>{metrics.campaign_drafts.length ? <div className="proposal-grid">{metrics.campaign_drafts.map(item => <article className="proposal-card" key={item.id}><div className="proposal-card__top"><span className="icon-tile icon-tile--gold"><Icon name="spark" size={21} /></span><span className="proposal-card__tag">PROPUESTA</span></div><h3>{item.label}</h3><p className="proposal-card__basis">{item.basis}</p><p>{item.suggestion}</p>{item.message && <blockquote>{item.message}</blockquote>}</article>)}</div> : <EmptyState icon="spark" title="Aún no hay propuestas" description="Cuando existan señales suficientes, las recomendaciones aparecerán aquí." />}</section>
      </>}
    </div>
  </main>;
}
