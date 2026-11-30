"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { EmptyState, Icon, PageSkeleton, SectionTitle } from "@/components/ProductUI";
import { useAuthSession } from "@/components/AuthSessionContext";
import { api, type CustomerAccountSummary, type Merchant } from "@/lib/api";

export default function MerchantDiscoveryPage() {
  const session = useAuthSession();
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [accounts, setAccounts] = useState<CustomerAccountSummary[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [commerce, cards] = await Promise.all([api.merchants(), api.loyaltyAccounts()]);
      setMerchants(commerce); setAccounts(cards); setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "No fue posible cargar los comercios.");
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const matching = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase("es-CO");
    return merchants.filter(merchant => !needle ||
      `${merchant.name} ${merchant.sector} ${merchant.programs.map(program => program.name).join(" ")}`
        .toLocaleLowerCase("es-CO").includes(needle));
  }, [merchants, query]);
  const firstName = session?.name.trim().split(/\s+/)[0] || "bienvenido";

  return <main className="product-page discovery-page">
    <div className="page-intro"><div><span className="eyebrow">Tu Vínculo con cada comercio</span><h1>Hola, {firstName}<span className="heading-period">.</span></h1><p>Encuentra comercios, únete a sus programas y lleva tus recompensas en un mismo lugar.</p></div></div>
    {error && <div className="notice notice--error" role="alert"><Icon name="refresh" /><div><strong>No pudimos actualizar los comercios</strong><p>{error}</p></div><button type="button" className="text-button" onClick={() => void load()}>Reintentar</button></div>}
    {loading && !merchants.length && !accounts.length && <PageSkeleton />}

    {!loading && <>
      <section className="product-section discovery-memberships"><SectionTitle eyebrow="Ya haces parte" title="Tus cartillas" />
        {accounts.length ? <div className="membership-grid">{accounts.map(card => <Link className="membership-card" href={`/loyalty/program/${card.program_id}`} key={card.member_id}><span className="membership-card__mark"><Icon name="wallet" size={22} /></span><span className="membership-card__merchant">{card.merchant_name}</span><strong>{card.program_name}</strong><span className="membership-card__balance">{card.balance} <small>de {card.reward_stamps} sellos</small></span><span className="membership-card__action">Ver cartilla <Icon name="arrow" size={16} /></span></Link>)}</div> : <EmptyState icon="wallet" title="Aún no tienes cartillas" description="Explora los comercios y únete al programa que más te interese." />}
      </section>

      <section className="product-section discovery-commerce"><SectionTitle eyebrow="Cerca de tus intereses" title="Explora comercios" />
        <label className="merchant-search"><Icon name="scan" size={18} /><span className="sr-only">Buscar comercios</span><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Busca por comercio, sector o programa" type="search" /></label>
        {matching.length ? <div className="merchant-grid">{matching.map(merchant => <Link className="merchant-card" href={`/loyalty/merchant/${merchant.id}`} key={merchant.id}><span className="merchant-card__symbol">{merchant.name.slice(0, 1).toLocaleUpperCase("es-CO")}</span><span className="merchant-card__sector">{merchant.sector}</span><h3>{merchant.name}</h3><p>{merchant.programs.length ? merchant.programs.map(program => program.name).join(" · ") : "Programa por anunciar"}</p><span className="merchant-card__action">Conocer comercio <Icon name="arrow" size={17} /></span></Link>)}</div> : <EmptyState icon="scan" title={query ? "No encontramos coincidencias" : "Aún no hay comercios"} description={query ? "Prueba otro nombre o sector." : "Los comercios disponibles aparecerán aquí."} />}
      </section>
    </>}
  </main>;
}
