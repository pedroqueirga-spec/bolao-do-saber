"use client";
import { use, useCallback, useEffect, useState } from "react";
import { AdminNav } from "@/components/AdminNav";
import { Alert } from "@/components/Alert";
import { RequireAuth, Spinner } from "@/components/Guards";
import { api } from "@/lib/api";
import type { RoundT } from "@/lib/types";

type Q = { id: number; position: number; statement: string; correct: string; status: string; hits: number; answers: number };
type Summary = { round: RoundT; questions: Q[]; pending_from_other_rounds: { statement: string; origin_round: number; correct: string }[];
  deferred: string[]; participants: number; best_points: number; waiting: string[]; excluded_now: string[]; can_send: boolean; results_version: number };

function Conferencia({ id }: { id: string }) {
  const [s, setS] = useState<Summary | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [form, setForm] = useState<{ id: number; mode: "void" | "override" } | null>(null);
  const [text, setText] = useState("");
  const [json, setJson] = useState("");
  const load = useCallback(() => api<Summary>(`/api/admin/rounds/${id}/review`).then(setS).catch((e) => setMsg({ kind: "error", text: e.message })), [id]);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<{ message?: string }>, ok?: string) => {
    setMsg(null);
    try { const r = await fn(); setMsg({ kind: "success", text: ok || r.message || "Feito." }); setForm(null); await load(); }
    catch (e) { setMsg({ kind: "error", text: (e as Error).message }); }
  };
  if (!s) return msg ? <Alert kind={msg.kind}>{msg.text}</Alert> : <Spinner />;
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-bold">Conferência — Rodada {s.round.number}</h1>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      {s.waiting.length > 0 && <Alert kind="warn">Aguardando: {s.waiting.join(", ")}.</Alert>}
      <p>Participantes: <strong>{s.participants}</strong> · Maior pontuação: <strong>{s.best_points}</strong>{s.results_version > 0 ? ` · versão ${s.results_version + 1} dos resultados` : ""}</p>
      <div className="card overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Gabarito</caption>
          <thead className="border-b border-[var(--border)]"><tr><th className="p-3">#</th><th className="p-3">Pergunta</th><th className="p-3">Resposta certa</th><th className="p-3 text-right">Acertos</th><th className="p-3"></th></tr></thead>
          <tbody>{s.questions.map((q) => (
            <tr key={q.id} className="border-b border-[var(--border)] align-top last:border-0">
              <td className="p-3">{q.position}</td><td className="p-3">{q.statement}</td><td className="p-3 font-semibold">{q.correct}</td>
              <td className="p-3 text-right">{q.hits}/{q.answers}</td>
              <td className="space-x-2 p-3 text-right whitespace-nowrap">
                <button className="underline" onClick={() => { setForm({ id: q.id, mode: "override" }); setJson(""); setText(""); }}>Corrigir gabarito</button>
                {q.status !== "void" && <button className="underline text-red-700" onClick={() => { setForm({ id: q.id, mode: "void" }); setText(""); }}>Anular</button>}
              </td>
            </tr>))}
          </tbody>
        </table>
      </div>
      {form && (
        <div className="card space-y-3 p-4">
          {form.mode === "void" ? (<>
            <label className="block"><span className="label">Motivo da anulação (aparece para os participantes)</span><input className="input" value={text} onChange={(e) => setText(e.target.value)} /></label>
            <button className="btn-danger" onClick={() => act(() => api(`/api/admin/questions/${form.id}/void`, { method: "POST", json: { reason: text } }), "Pergunta anulada e pontuação recalculada.")}>Confirmar anulação</button>
          </>) : (<>
            <label className="block"><span className="label">Resposta certa (JSON). Ex.: {'{"choice":"sim"}'}, {'{"choices":["12","15"]}'}, {'{"number":4}'}, {'{"home":2,"away":1}'}, {'{"player_ids":[123]}'}</span>
              <input className="input font-mono" value={json} onChange={(e) => setJson(e.target.value)} /></label>
            <label className="block"><span className="label">Texto do gabarito</span><input className="input" value={text} onChange={(e) => setText(e.target.value)} /></label>
            <button className="btn-primary" onClick={() => act(async () => {
              let correct: unknown;
              try { correct = JSON.parse(json); } catch { throw new Error("JSON inválido."); }
              return api(`/api/admin/questions/${form.id}/override`, { method: "POST", json: { correct, display: text } });
            }, "Gabarito corrigido e pontuação recalculada.")}>Salvar correção</button>
          </>)}
          <button className="btn-secondary" onClick={() => setForm(null)}>Cancelar</button>
        </div>
      )}
      {s.pending_from_other_rounds.length > 0 && <section className="card p-4"><h2 className="font-bold">Pendentes de rodadas anteriores creditadas aqui</h2>
        <ul className="ml-4 list-disc text-sm">{s.pending_from_other_rounds.map((p, i) => <li key={i}>Rodada {p.origin_round}: {p.statement} — {p.correct}</li>)}</ul></section>}
      {s.deferred.length > 0 && <Alert kind="warn">Pendentes (jogo adiado): {s.deferred.join("; ")}</Alert>}
      <div className="flex flex-wrap gap-3">
        <button className="btn-primary" disabled={!s.can_send}
          onClick={() => confirm("Enviar os resultados por e-mail para todos os participantes?") && act(() => api(`/api/admin/rounds/${id}/send-results`, { method: "POST" }))}>
          Confirmar e enviar
        </button>
        {s.round.status === "results_sent" && <button className="btn-secondary" onClick={() => act(() => api(`/api/admin/rounds/${id}/resend-results`, { method: "POST" }))}>Reabrir para reenviar após correção</button>}
      </div>
    </div>
  );
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <RequireAuth admin><AdminNav /><Conferencia id={id} /></RequireAuth>;
}
