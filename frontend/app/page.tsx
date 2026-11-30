"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Countdown } from "@/components/Countdown";
import { Spinner } from "@/components/Guards";
import { api } from "@/lib/api";
import { APP_NAME } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { RoundPayload } from "@/lib/types";

type Top = { items: { rank: number; display_name: string; points: number }[] };

export default function Home() {
  const { user } = useSession();
  const [data, setData] = useState<RoundPayload | null>(null);
  const [top, setTop] = useState<Top | null>(null);
  useEffect(() => {
    api<RoundPayload>("/api/rounds/current").then(setData).catch(() => setData({ round: null, questions: [] }));
    api<Top>("/api/ranking?size=5").then(setTop).catch(() => {});
  }, [user?.id]);
  const r = data?.round;
  const open = data?.questions.some((q) => q.state === "aberta");
  return (
    <div className="space-y-6">
      <section className="rounded-2xl bg-campo-600 px-5 py-8 text-white sm:px-8">
        <h1 className="text-2xl font-extrabold sm:text-3xl">{APP_NAME}</h1>
        <p className="mt-2 max-w-xl text-campo-50">A cada rodada do Brasileirão, 10 perguntas sobre o que vai acontecer em campo. Correção automática com os dados oficiais e ranking acumulado no campeonato inteiro.</p>
        {!data ? <div className="mt-4"><Spinner /></div> : r ? (
          <div className="mt-5 rounded-xl bg-white/10 p-4">
            <p className="text-lg font-bold">Rodada {r.number} — {r.status_label}</p>
            {open ? (
              <>
                <p className="mt-1"><Countdown seconds={r.seconds_to_first_kickoff} label="Faltam" labelClassName="text-campo-50" /> para o primeiro jogo ({r.first_kickoff_local})</p>
                <Link href={`/rodada/${r.number}`} className="btn mt-4 bg-ouro-400 text-campo-700 no-underline hover:bg-ouro-500">
                  {user ? "Responder agora" : "Jogar agora"}
                </Link>
              </>
            ) : (
              <Link href={`/rodada/${r.number}`} className="btn mt-4 bg-white text-campo-700 no-underline">Ver rodada</Link>
            )}
          </div>
        ) : <p className="mt-4">As rodadas aparecem aqui assim que o campeonato começar.</p>}
        {!user && <p className="mt-4 text-sm">Novo por aqui? <Link href="/cadastro" className="font-bold text-white underline">Cadastre-se grátis</Link> — quem entra no meio do campeonato começa com 0 pontos e joga a partir da rodada aberta.</p>}
      </section>
      <section className="card p-5" aria-labelledby="top5">
        <h2 id="top5" className="mb-3 text-lg font-bold">Ranking geral</h2>
        {top?.items.length ? (
          <ol className="space-y-1">{top.items.map((t) => (
            <li key={t.rank} className="flex justify-between"><span>{t.rank}º {t.display_name}</span><strong>{t.points} pts</strong></li>))}
          </ol>
        ) : <p className="muted">O ranking aparece depois da primeira rodada corrigida.</p>}
        <Link href="/ranking" className="mt-3 inline-block">Ver ranking completo</Link>
      </section>
    </div>
  );
}
