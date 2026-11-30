export const lifecycleLabels = Object.freeze({
  new: "Nuevos",
  enrolled_no_visits: "Sin primera visita",
  insufficient_history: "Historial breve",
  established: "Con historial",
});

export const signalLabels = Object.freeze({
  usual_pace: "Ritmo habitual",
  visit_delay: "Visita demorada",
  high_inactivity: "Inactividad elevada",
  historical_long_gap: "Pausa en el historial",
  possible_frequency_change: "Posible cambio de ritmo",
  possible_reactivation: "Posible reactivación",
});

export const opportunityLabels = Object.freeze({
  first_visit_activation: "Primera visita",
  reward_available: "Recompensa disponible",
  one_stamp_to_reward: "A un sello",
  customer_recovery: "Invitar a volver",
  loyalty: "Reconocer fidelidad",
});

export const lifecycleOrder = Object.freeze(["established", "new", "enrolled_no_visits", "insufficient_history"]);
export const signalOrder = Object.freeze(["high_inactivity", "visit_delay", "possible_frequency_change", "possible_reactivation", "historical_long_gap", "usual_pace"]);
export const opportunityOrder = Object.freeze(["first_visit_activation", "customer_recovery", "one_stamp_to_reward", "reward_available", "loyalty"]);

/** @template {{ lifecycle: string, program_id: string, signals: { code: string }[], opportunities: { code: string }[] }} T
 * @param {T[]} cards
 * @param {{ lifecycle?: string, signal?: string, opportunity?: string, program?: string }} filters
 * @returns {T[]}
 */
export function filterIntelligenceCards(cards, filters) {
  return cards.filter(card =>
    (!filters.lifecycle || card.lifecycle === filters.lifecycle) &&
    (!filters.signal || card.signals.some(item => item.code === filters.signal)) &&
    (!filters.opportunity || card.opportunities.some(item => item.code === filters.opportunity)) &&
    (!filters.program || card.program_id === filters.program));
}

/** @param {Record<string, number>} counts @param {number} total @param {readonly string[]} order */
export function distribution(counts, total, order) {
  return order.map(code => ({ code, count: counts[code] ?? 0,
    percent: total > 0 ? (counts[code] ?? 0) / total * 100 : 0 }));
}
