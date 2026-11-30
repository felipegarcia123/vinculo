"use client";

import { useEffect, useRef, useState } from "react";
import type { QRCamera } from "qr/dom.js";

type ScanPurpose = "visit" | "redemption";

function cameraErrorMessage(cause: unknown): string {
  const name = cause instanceof Error ? cause.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "No se concedió acceso a la cámara. Activa el permiso en el navegador o introduce el código manualmente.";
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return "No encontramos una cámara disponible. Introduce el código manualmente.";
  }
  if (name === "NotReadableError") {
    return "La cámara está ocupada por otra aplicación. Ciérrala o introduce el código manualmente.";
  }
  return "No pudimos iniciar la cámara. Inténtalo de nuevo o introduce el código manualmente.";
}

export function QrCameraScanner({ purpose, onScan, onClose }: {
  purpose: ScanPurpose;
  onScan: (token: string, purpose: ScanPurpose) => void;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [starting, setStarting] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let stopped = false;
    let camera: QRCamera | null = null;
    let frame = 0;
    let reading = false;
    let delivered = false;

    function stop() {
      stopped = true;
      window.cancelAnimationFrame(frame);
      camera?.stop();
      camera = null;
      if (videoRef.current) videoRef.current.srcObject = null;
    }

    function closeWhenHidden() {
      if (document.visibilityState === "hidden") { stop(); onClose(); }
    }

    async function start() {
      if (!window.isSecureContext) {
        setError("La cámara requiere HTTPS o localhost. Introduce el código manualmente.");
        setStarting(false);
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        setError("Este navegador no ofrece acceso a la cámara. Introduce el código manualmente.");
        setStarting(false);
        return;
      }
      const video = videoRef.current;
      if (!video) return;
      try {
        // Load the decoder only after the cashier chooses to open the camera.
        const { QRCanvas, rearCamera } = await import("qr/dom.js");
        if (stopped) return;
        const opened = await rearCamera(video);
        if (stopped) { opened.stop(); return; }
        camera = opened;
        await video.play();
        if (stopped) return;
        const canvas = new QRCanvas();
        setStarting(false);

        async function scanFrame() {
          if (stopped || delivered || reading) return;
          reading = true;
          try {
            const result = await opened.readFrame(canvas);
            const token = typeof result === "string" ? result
              : Array.isArray(result) ? result.find((value): value is string => typeof value === "string") : undefined;
            if (token && !stopped && !delivered) {
              delivered = true;
              stop();
              onScan(token.trim(), purpose);
              return;
            }
          } catch {
            if (!stopped) {
              stop();
              setError("No pudimos leer la imagen. Cierra el escáner e inténtalo de nuevo o usa el código manual.");
            }
            return;
          } finally {
            reading = false;
          }
          if (!stopped && !delivered) frame = window.requestAnimationFrame(() => { void scanFrame(); });
        }
        frame = window.requestAnimationFrame(() => { void scanFrame(); });
      } catch (cause) {
        if (!stopped) {
          stop();
          setError(cameraErrorMessage(cause));
          setStarting(false);
        }
      }
    }

    document.addEventListener("visibilitychange", closeWhenHidden);
    window.addEventListener("pagehide", stop);
    void start();
    return () => {
      document.removeEventListener("visibilitychange", closeWhenHidden);
      window.removeEventListener("pagehide", stop);
      stop();
    };
  }, [onClose, onScan, purpose]);

  return <section className="qr-camera" aria-label={purpose === "visit" ? "Escáner QR de visita" : "Escáner QR de canje"}>
    <div className="qr-camera__heading"><h2>Escanear QR de {purpose === "visit" ? "visita" : "canje"}</h2>
      <button type="button" className="vinculo-demo-secondary-button" onClick={onClose}>Cerrar cámara</button></div>
    <video ref={videoRef} autoPlay muted playsInline aria-label="Vista previa de la cámara" />
    {starting && !error && <p role="status">Iniciando cámara…</p>}
    {error && <p className="loyalty-feedback loyalty-feedback--error" role="alert">{error}</p>}
    <p className="qr-camera__help">Coloca el código dentro de la imagen. La lectura llenará el campo; confirma la operación después.</p>
  </section>;
}
