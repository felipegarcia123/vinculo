"use client";

import { useState, type FormEvent } from "react";
import { api, type CopilotAnswer, type CopilotTopic } from "@/lib/api";
import { appendCopilotTurn, providerNotice, validCopilotQuestion } from "@/lib/copilot-view.mjs";
import { Icon } from "@/components/ProductUI";

const suggestions = [
  "¿Qué clientes necesitan una primera visita?",
  "¿Qué señales de inactividad observamos?",
  "¿Hay recompensas disponibles?",
  "¿Cómo va la fidelización?",
];
const count = (value: number) => new Intl.NumberFormat("es-CO").format(value);

function Answer({ data }: { data: CopilotAnswer }) {
  return <div className="copilot-answer"><div className="copilot-answer__meta"><span>{data.mode === "llm" ? "Análisis asistido" : "Análisis basado en reglas"}</span><small>{providerNotice(data.provider_status)}</small></div>
    {data.evidence_level === "limited" && <p className="copilot-limited"><Icon name="insight" size={16} /> Historial limitado: evita sacar conclusiones sobre hábitos.</p>}
    <div className="copilot-answer__block"><span className="eyebrow">Hechos observados</span><div className="copilot-facts">{data.facts.map(fact => <div key={fact.key}><strong>{count(fact.value)}</strong><span>{fact.label}</span></div>)}</div></div>
    <div className="copilot-answer__block"><span className="eyebrow">Interpretación</span><p>{data.interpretation}</p></div>
    <div className="copilot-answer__block"><span className="eyebrow">Recomendaciones</span>{data.recommendations.length ? <div className="copilot-recs">{data.recommendations.map(item => <article key={item.code}><strong>{item.title}</strong><p>{item.reason}</p><small>Fundamento: {item.evidence.map(evidence => `${evidence.label}: ${count(evidence.value)}`).join(" · ")}</small></article>)}</div> : <p>Aún no hay una oportunidad sustentada para esta pregunta. Registra más actividad y vuelve a consultar.</p>}</div>
    {data.campaign_draft && <div className="copilot-draft"><span className="eyebrow">Borrador · no enviado</span><h4>{data.campaign_draft.title}</h4><p>{data.campaign_draft.message}</p><small>Audiencia orientativa: {count(data.campaign_draft.audience_count)} cartillas · {data.campaign_draft.audience_basis}. No se ha guardado ni enviado.</small></div>}
  </div>;
}

export function OwnerCopilot() {
  const [question, setQuestion] = useState("");
  const [previousTopic, setPreviousTopic] = useState<CopilotTopic | undefined>();
  const [turns, setTurns] = useState<{ id: number; question: string; answer: CopilotAnswer }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function ask(text: string, draftCampaign: boolean) {
    const clean = text.trim();
    if (busy || !validCopilotQuestion(clean)) return;
    setBusy(true); setError("");
    try {
      const answer = await api.askLoyaltyCopilot({ question: clean, draft_campaign: draftCampaign, previous_topic: previousTopic });
      setTurns(current => appendCopilotTurn(current, { id: Date.now(), question: clean, answer }));
      setPreviousTopic(answer.topic);
      setQuestion("");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "No pudimos preparar una respuesta. Inténtalo de nuevo."); }
    finally { setBusy(false); }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void ask(question, false);
  }

  return <div className="copilot" aria-labelledby="copilot-title"><div className="copilot__heading"><span className="icon-tile icon-tile--gold"><Icon name="spark" size={22} /></span><div><span className="eyebrow">Copilot comercial · basado en reglas</span><h3 id="copilot-title">Pregunta sobre tu comercio</h3><p>Interpreta datos observados y explora recomendaciones. La IA generativa está desactivada; las respuestas no ejecutan campañas ni modifican cartillas.</p></div></div>
    {turns.length === 0 && <div className="copilot-prompts"><span>Prueba con una pregunta</span><div>{suggestions.map(prompt => <button type="button" key={prompt} disabled={busy} onClick={() => void ask(prompt, false)}>{prompt}<Icon name="arrow" size={15} /></button>)}</div></div>}
    {turns.length > 0 && <div className="copilot-thread" aria-live="polite">{turns.map(turn => <div className="copilot-turn" key={turn.id}><p className="copilot-question">{turn.question}</p><Answer data={turn.answer} /></div>)}</div>}
    {error && <p className="copilot-error" role="alert">{error} <button type="button" onClick={() => void ask(question, false)}>Reintentar</button></p>}
    <form className="copilot-compose" onSubmit={onSubmit}><label htmlFor="copilot-question">Tu pregunta</label><textarea id="copilot-question" value={question} onChange={event => setQuestion(event.target.value)} maxLength={400} minLength={3} rows={2} placeholder="Por ejemplo: ¿qué oportunidades de recuperación hay?" disabled={busy} /><div><small>Sin nombres ni datos personales. Las respuestas se basan en tu comercio.</small><span><button type="button" className="button button--secondary" disabled={busy || !validCopilotQuestion(question)} onClick={() => void ask(question, true)}>Crear borrador</button><button type="submit" className="button button--primary" disabled={busy || !validCopilotQuestion(question)}><Icon name="arrow" size={17} />{busy ? "Analizando…" : "Consultar"}</button></span></div></form>
  </div>;
}
