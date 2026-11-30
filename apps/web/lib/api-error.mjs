/** Turn API failures into short messages suitable for the product UI. */
export function apiErrorMessage(status, path, body) {
  const detail = body && typeof body === "object" ? body.detail : undefined;
  const qrFlow = path.startsWith("/loyalty/qr") || path === "/loyalty/demo/cashier/purchase";

  if (status < 500 && typeof detail === "string") {
    const message = detail.trim();
    if (message && message.length <= 200 && !/[<>\r\n]/.test(message)) return message;
  }
  if (status === 422) return qrFlow
    ? "El código QR no tiene un formato válido. Revisa el código e inténtalo de nuevo."
    : "Revisa los datos ingresados e inténtalo de nuevo.";
  if (qrFlow && status === 404) return "No encontramos ese código QR. Pide al cliente que genere uno nuevo.";
  if (qrFlow && status === 410) return "El código QR venció. Pide al cliente que genere uno nuevo.";
  if (qrFlow && status === 409) return "Este código QR ya se utilizó o no puede procesarse.";
  if (status === 401) return "Tu sesión venció. Inicia sesión nuevamente.";
  if (status === 403) return "Tu cuenta no tiene permiso para realizar esta acción.";
  return "No fue posible completar la solicitud. Inténtalo de nuevo.";
}
