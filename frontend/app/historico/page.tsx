"use client";
import { useEffect, useState } from "react";
import { Alert } from "@/components/Alert";
import { RequireAuth, Spinner } from "@/components/Guards";
import { QuestionCard } from "@/components/QuestionCard";
import { api } from "@/lib/api";
import type { QuestionT, RoundT } from "@/lib/types";

type H = { total_points: number; rounds: { round: RoundT; questions: QuestionT[]; points: number; rank: number | null; season_rank: number | null }[] };

function Historico() {
  const [data, setData] = useState<H | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<H>("/api/me/history").then(setData).catch((e) => setError(e.message)); }, []);
  if (error) return <Alert kind="error">{error}</Alert>;
  if (!data) return <Spinner />;
  return (
    <section>
      <h1 className="text-2xl font-bold">Meu histórico</h1>
      <p className="mb-4 muted">Total acumulado: <strong>{data.total_points} pontos</strong></p>
      {data.rounds.length === 0 && <Alert>Você ainda não respondeu nenhuma rodada.</Alert>}
      <div className="space-y-3">
        {data.rounds.map((r) => (
          <details key={r.round.id} className="card p-4" open={data.rounds[0] === r}>
            <summary className="cursor-pointer text-lg font-semibold">
              Rodada {r.round.number} — {r.points} pts{r.rank ? ` · ${r.rank}º na rodada` : ""}{r.season_rank ? ` · ${r.season_rank}º no geral` : ""}
            </summary>
            <div className="mt-3 space-y-3">{r.questions.map((q) => <QuestionCard key={q.id} q={q} value={null} readOnly />)}</div>
          </details>
        ))}
      </div>
    </section>
  );
}

export default function Page() { return <RequireAuth><Historico /></RequireAuth>; }
