/** @param {string} text */
export function validCopilotQuestion(text) {
  const length = text.trim().length;
  return length >= 3 && length <= 400;
}

/** @template T @param {T[]} current @param {T} next @returns {T[]} */
export function appendCopilotTurn(current, next) {
  return [...current.slice(-7), next];
}

/** @param {"available" | "unconfigured" | "error"} status */
export function providerNotice(status) {
  if (status === "error") return "El proveedor no respondió; se muestran reglas verificables.";
  if (status === "unconfigured") return "IA generativa desactivada; se muestran reglas verificables.";
  return "";
}
