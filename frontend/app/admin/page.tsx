"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { AdminNav } from "@/components/AdminNav";
import { Alert } from "@/components/Alert";
import { RequireAuth, Spinner } from "@/components/Guards";
import { api } from "@/lib/api";
import type { RoundT } from "@/lib/types";

type R = RoundT & { questions_ok: number; is_simulation: boolean };
const ACTION: Record<string, string> = { in_review: "Revisar rascunho", closed: "Conferir e enviar", published: "Ver", locked: "Ver", closing: "Ver" };

function Rounds() {
  const [rounds, setRounds] = useState<R[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<{ rounds: R[] }>("/api/admin/rounds").then((r) => setRounds(r.rounds)).catch((e) => setError(e.message)); }, []);
  if (error) return <Alert kind="error">{error}</Alert>;
  if (!rounds) return <Spinner />;
  const pending = rounds.filter((r) => r.status === "in_review" || r.status === "closed");
  return (
    <>
      {pending.length > 0 && <div className="mb-4"><Alert kind="warn">
        {pending.map((r) => <span key={r.id} className="mr-3"><Link href={r.status === "closed" ? `/admin/rodadas/${r.id}/conferencia` : `/admin/rodadas/${r.id}`}>Rodada {r.number}: {ACTION[r.status]}</Link></span>)}
      </Alert></div>}
      <div className="card overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-[var(--border)]"><tr><th className="p-3">Rodada</th><th className="p-3">Situação</th><th className="p-3">1º jogo</th><th className="p-3">Perguntas</th><th className="p-3"></th></tr></thead>
          <tbody>{rounds.map((r) => (
            <tr key={r.id} className="border-b border-[var(--border)] last:border-0">
              <td className="p-3 font-bold">{r.number}{r.is_simulation ? " (simulação)" : ""}</td>
              <td className="p-3">{r.status_label}</td><td className="p-3">{r.first_kickoff_local}</td><td className="p-3">{r.questions_ok}</td>
              <td className="p-3 text-right">
                <Link href={`/admin/rodadas/${r.id}`}>Abrir</Link>
                {["closed", "results_sent"].includes(r.status) && <> · <Link href={`/admin/rodadas/${r.id}/conferencia`}>Conferência</Link></>}
              </td>
            </tr>))}
          </tbody>
        </table>
      </div>
    </>
  );
}
export default function Page() { return <RequireAuth admin><h1 className="mb-3 text-2xl font-bold">Painel do administrador</h1><AdminNav /><Rounds /></RequireAuth>; }
