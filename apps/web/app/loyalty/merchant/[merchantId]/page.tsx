"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { EmptyState, Icon, PageSkeleton, SectionTitle } from "@/components/ProductUI";
import { api, type Merchant } from "@/lib/api";

export default function MerchantDetailPage() {
  const { merchantId } = useParams<{ merchantId: string }>();
  const router = useRouter();
  const [merchant, setMerchant] = useState<Merchant | null>(null);
  const [loading, setLoading] = useState(true);
  const [joining, setJoining] = useState<string | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try { setMerchant(await api.merchant(merchantId)); setError(""); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "No fue posible cargar el comercio."); }
    finally { setLoading(false); }
  }, [merchantId]);
  useEffect(() => { void load(); }, [load]);

  async function join(programId: string) {
    if (joining) return;
    setJoining(programId); setError("");
    try {
      await api.joinProgram(merchantId, programId);
      router.push(`/loyalty/program/${programId}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No fue posible unirte al programa.");
      setJoining(null);
    }
  }

  return <main className="product-page merchant-detail-page">
    <Link href="/loyalty" className="back-link">← Todos los comercios</Link>
    {loading && !merchant && <PageSkeleton />}
    {error && <div className="notice notice--error" role="alert"><Icon name="refresh" /><div><strong>No pudimos completar la solicitud</strong><p>{error}</p></div><button type="button" className="text-button" onClick={() => void load()}>Reintentar</button></div>}
    {merchant && <>
      <section className="merchant-hero"><div className="merchant-hero__mark">{merchant.name.slice(0, 1).toLocaleUpperCase("es-CO")}</div><div><span className="eyebrow">{merchant.sector}</span><h1>{merchant.name}<span className="heading-period">.</span></h1><p>{merchant.branch_name ?? "Programa de fidelización disponible"}</p></div></section>
      <section className="product-section"><SectionTitle eyebrow="Recompensas para tus visitas" title="Programas disponibles" />
        {merchant.programs.length ? <div className="merchant-program-list">{merchant.programs.map(program => <article className="merchant-program-card" key={program.id}><span className="icon-tile icon-tile--gold"><Icon name="gift" size={24} /></span><div><h3>{program.name}</h3><p>Acumula {program.stamps_per_purchase} {program.stamps_per_purchase === 1 ? "sello" : "sellos"} por compra elegible. Meta: {program.reward_stamps} sellos.</p></div>{program.joined ? <Link href={`/loyalty/program/${program.id}`} className="button button--secondary">Ver mi cartilla <Icon name="arrow" size={17} /></Link> : <button type="button" className="button button--primary" disabled={!!joining} onClick={() => void join(program.id)}>{joining === program.id ? "Uniéndote…" : "Unirme al programa"} <Icon name="arrow" size={17} /></button>}</article>)}</div> : <EmptyState icon="gift" title="Todavía no hay programas activos" description="Vuelve más adelante para conocer sus recompensas." />}
      </section>
    </>}
  </main>;
}
