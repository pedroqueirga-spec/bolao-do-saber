"use client";
import { useEffect, useState } from "react";
import { Alert } from "@/components/Alert";
import { api } from "@/lib/api";

type Item = { rank: number; display_name: string; points: number; correct: number; exact: number; delta?: number | null };
type Resp = { items: Item[]; total: number; round?: { number: number } };

export default function RankingPage() {
  const [tab, setTab] = useState<"geral" | "rodada">("geral");
  const [roundNo, setRoundNo] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Resp | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ round: { number: number } | null }>("/api/rounds/current").then((r) => r.round && setRoundNo(String(r.round.number))).catch(() => {});
  }, []);
  useEffect(() => {
    const id = setTimeout(async () => {
      setError(null);
      const qs = `?page=${page}&size=50${q ? `&q=${encodeURIComponent(q)}` : ""}`;
      try {
        if (tab === "geral") setData(await api<Resp>(`/api/ranking${qs}`));
        else if (roundNo) setData(await api<Resp>(`/api/ranking/rodada/${roundNo}${qs}`));
      } catch (e) { setError((e as Error).message); setData(null); }
    }, 250);
    return () => clearTimeout(id);
  }, [tab, q, page, roundNo]);

  return (
    <section>
      <h1 className="mb-4 text-2xl font-bold">Ranking</h1>
      <div role="tablist" aria-label="Tipo de ranking" className="mb-4 flex gap-2">
        {(["geral", "rodada"] as const).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "btn-primary" : "btn-secondary"}
            onClick={() => { setTab(t); setPage(1); }}>{t === "geral" ? "Geral" : "Da rodada"}</button>
        ))}
      </div>
      <div className="mb-4 flex flex-wrap gap-3">
        <label className="min-w-56 flex-1"><span className="label">Buscar pelo apelido</span>
          <input className="input" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Ex.: Ana" /></label>
        {tab === "rodada" && (
          <label className="w-32"><span className="label">Rodada</span>
            <input className="input" type="number" min={1} max={38} value={roundNo} onChange={(e) => setRoundNo(e.target.value)} /></label>
        )}
      </div>
      {error && <Alert kind="error">{error}</Alert>}
      {data && (data.items.length === 0 ? <Alert>Ninguém encontrado.</Alert> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Ranking {tab === "geral" ? "geral" : `da rodada ${roundNo}`}</caption>
            <thead className="border-b border-[var(--border)]"><tr>
              <th scope="col" className="p-3">#</th><th scope="col" className="p-3">Apelido</th>
              <th scope="col" className="p-3 text-right">Pontos</th><th scope="col" className="p-3 text-right">Acertos</th>
              <th scope="col" className="hidden p-3 text-right sm:table-cell">Placares exatos</th>
              {tab === "geral" && <th scope="col" className="p-3 text-right"><span className="sr-only">Variação</span></th>}
            </tr></thead>
            <tbody>{data.items.map((i) => (
              <tr key={`${i.rank}-${i.display_name}`} className="border-b border-[var(--border)] last:border-0">
                <td className="p-3 font-bold">{i.rank}º</td><td className="p-3">{i.display_name}</td>
                <td className="p-3 text-right font-bold">{i.points}</td><td className="p-3 text-right">{i.correct}</td>
                <td className="hidden p-3 text-right sm:table-cell">{i.exact}</td>
                {tab === "geral" && <td className="p-3 text-right text-xs">{i.delta ? (i.delta > 0 ? <span className="text-campo-600" aria-label={`subiu ${i.delta}`}>▲{i.delta}</span> : <span className="text-red-700" aria-label={`caiu ${-i.delta}`}>▼{-i.delta}</span>) : ""}</td>}
              </tr>))}
            </tbody>
          </table>
        </div>
      ))}
      {data && data.total > 50 && (
        <div className="mt-4 flex gap-2">
          <button className="btn-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Anterior</button>
          <button className="btn-secondary" disabled={page * 50 >= data.total} onClick={() => setPage(page + 1)}>Próxima</button>
        </div>
      )}
      <p className="mt-4 text-sm muted">Desempate: 1) mais acertos; 2) mais placares exatos; 3) cadastro mais antigo.</p>
    </section>
  );
}
