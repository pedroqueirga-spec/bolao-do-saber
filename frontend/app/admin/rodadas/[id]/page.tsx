"use client";
import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { AdminNav } from "@/components/AdminNav";
import { Alert } from "@/components/Alert";
import { RequireAuth, Spinner } from "@/components/Guards";
import { QuestionCard } from "@/components/QuestionCard";
import { api } from "@/lib/api";
import type { MatchT, QuestionT, RoundT } from "@/lib/types";

type AQ = QuestionT & { status: string; template_key: string; is_manual: boolean; answers: number };
type Detail = { round: RoundT; publish: { approved: number; needed: number; can_publish: boolean; reasons: string[] };
  matches: (MatchT & { excluded: boolean; moved_from_round: boolean })[]; questions: AQ[]; rejected: { id: number; statement: string }[] };
type Manual = { template_key: string; name: string; variants: { variant: string; statement: string; points: number; used: boolean }[] };

function Editor({ q, onSaved }: { q: AQ; onSaved: () => void }) {
  const [statement, setStatement] = useState(q.statement);
  const [points, setPoints] = useState(q.points);
  const [rule, setRule] = useState(q.rule_text);
  const [labels, setLabels] = useState<Record<string, string>>(Object.fromEntries((q.options ?? []).map((o) => [o.value, o.label])));
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    try {
      await api(`/api/admin/questions/${q.id}`, { method: "PATCH", json: { statement, points, rule_text: rule, option_labels: q.options ? labels : null } });
      onSaved();
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="mt-3 space-y-3 rounded-lg border border-dashed border-[var(--border)] p-3">
      {err && <Alert kind="error">{err}</Alert>}
      <label className="block"><span className="label">Enunciado</span><textarea className="input" value={statement} onChange={(e) => setStatement(e.target.value)} /></label>
      <label className="block w-32"><span className="label">Pontos</span><input className="input" type="number" min={1} max={100} value={points} onChange={(e) => setPoints(Number(e.target.value))} /></label>
      {q.options && q.options.length <= 12 && <fieldset><legend className="label">Rótulos das opções (os valores não mudam)</legend>
        <div className="grid gap-2 sm:grid-cols-2">{q.options.map((o) => (
          <input key={o.value} className="input" aria-label={`Rótulo da opção ${o.value}`} value={labels[o.value]} onChange={(e) => setLabels({ ...labels, [o.value]: e.target.value })} />))}
        </div></fieldset>}
      <label className="block"><span className="label">Regra exibida</span><textarea className="input" rows={3} value={rule} onChange={(e) => setRule(e.target.value)} /></label>
      <button className="btn-primary" onClick={save}>Salvar (volta para rascunho)</button>
    </div>
  );
}

function Review({ id }: { id: string }) {
  const [d, setD] = useState<Detail | null>(null);
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [manual, setManual] = useState<Manual[] | null>(null);
  const [preview, setPreview] = useState<QuestionT[] | null>(null);
  const load = useCallback(() => api<Detail>(`/api/admin/rounds/${id}`).then(setD).catch((e) => setMsg({ kind: "error", text: e.message })), [id]);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    setMsg(null);
    try { const r = await fn() as { message?: string }; if (ok || r?.message) setMsg({ kind: "success", text: ok || r.message! }); await load(); }
    catch (e) { setMsg({ kind: "error", text: (e as Error).message }); }
  };
  if (!d) return msg ? <Alert kind={msg.kind}>{msg.text}</Alert> : <Spinner />;
  const editable = ["scheduled", "in_review"].includes(d.round.status);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="text-2xl font-bold">Rodada {d.round.number}</h1><p className="muted">{d.round.status_label} · 1º jogo {d.round.first_kickoff_local}</p></div>
        {["closed", "results_sent"].includes(d.round.status) && <Link href={`/admin/rodadas/${id}/conferencia`} className="btn-primary no-underline">Conferência</Link>}
      </div>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}

      <details className="card p-4"><summary className="cursor-pointer font-semibold">Jogos da rodada ({d.matches.length})</summary>
        <ul className="mt-2 space-y-1 text-sm">{d.matches.map((m) => (
          <li key={m.id}>{m.label} — {m.kickoff_local} {m.home_score != null && `(${m.home_score} x ${m.away_score})`}
            {m.moved_from_round && <span className="badge ml-2 bg-amber-100 text-amber-900">remarcado de outra rodada</span>}
            {m.excluded && <span className="badge ml-2 bg-red-100 text-red-900">fora da rodada</span>}</li>))}
        </ul></details>

      {editable && (
        <div className="card flex flex-wrap items-center gap-3 p-4">
          <strong>Aprovadas: {d.publish.approved}/{d.publish.needed}</strong>
          <button className="btn-secondary" onClick={() => api<{ questions: QuestionT[] }>(`/api/admin/rounds/${id}/preview`).then((r) => setPreview(r.questions))}>Pré-visualizar</button>
          <button className="btn-secondary" onClick={() => api<{ templates: Manual[] }>(`/api/admin/rounds/${id}/manual-options`).then((r) => setManual(r.templates))}>Criar pergunta manual</button>
          <button className="btn-primary ml-auto" disabled={!d.publish.can_publish}
            onClick={() => confirm(`Publicar a Rodada ${d.round.number} e avisar todos os participantes?`) && act(() => api(`/api/admin/rounds/${id}/publish`, { method: "POST" }))}>
            Publicar rodada
          </button>
          {!d.publish.can_publish && <p className="w-full text-sm muted">{d.publish.reasons.join(" ")}</p>}
          {d.round.status === "scheduled" && <button className="btn-secondary" onClick={() => act(() => api(`/api/admin/rounds/${id}/generate`, { method: "POST", json: { force: false } }), "Rascunho gerado.")}>Gerar rascunho agora</button>}
        </div>
      )}

      {manual && (
        <div className="card space-y-3 p-4">
          <div className="flex justify-between"><h2 className="font-bold">Criar pergunta manual</h2><button className="btn-secondary" onClick={() => setManual(null)}>Fechar</button></div>
          {manual.map((t) => (
            <div key={t.template_key}><p className="text-sm font-semibold">{t.name}</p>
              <ul className="ml-4 list-disc text-sm">{t.variants.map((v) => (
                <li key={v.variant}>{v.statement} ({v.points} pts) {v.used ? <span className="muted">— já está na rodada</span> :
                  <button className="ml-2 underline" onClick={() => act(() => api(`/api/admin/rounds/${id}/questions`, { method: "POST", json: { template_key: t.template_key, variant: v.variant } }), "Pergunta criada como rascunho.")}>adicionar</button>}</li>))}
              </ul></div>))}
        </div>
      )}

      {preview && (
        <div className="space-y-3 rounded-xl border-2 border-dashed border-campo-500 p-4">
          <div className="flex justify-between"><h2 className="font-bold">Pré-visualização (como o participante verá)</h2><button className="btn-secondary" onClick={() => setPreview(null)}>Fechar</button></div>
          {preview.map((q) => <QuestionCard key={q.id} q={q} value={null} readOnly />)}
        </div>
      )}

      <div className="space-y-4">
        {d.questions.map((q) => (
          <div key={q.id} className="card p-4">
            <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
              <span className="font-bold">{q.position ?? "—"}.</span>
              <span className={`badge ${q.status === "approved" ? "bg-campo-100 text-campo-700" : "bg-gray-200 text-gray-800"}`}>{
                { draft: "Rascunho", approved: "Aprovada", published: "Publicada", graded: "Corrigida", deferred: "Pendente", void: "Anulada" }[q.status] ?? q.status}</span>
              {q.is_manual && <span className="badge bg-sky-100 text-sky-900">manual</span>}
              <span className="muted">{q.template_key} · {q.points} pts · trava {q.lock_local} · {q.answers} resposta(s)</span>
            </div>
            <p className="font-semibold">{q.statement}</p>
            {q.options && <p className="mt-1 text-sm muted">Opções: {q.options.map((o) => o.label).join(" / ")}</p>}
            <p className="mt-1 text-sm muted">{q.rule_text}</p>
            {editable && (
              <div className="mt-3 flex flex-wrap gap-2">
                {q.status === "draft"
                  ? <button className="btn-primary" onClick={() => act(() => api(`/api/admin/questions/${q.id}/approve`, { method: "POST" }))}>Aprovar</button>
                  : <button className="btn-secondary" onClick={() => act(() => api(`/api/admin/questions/${q.id}/unapprove`, { method: "POST" }))}>Desfazer aprovação</button>}
                <button className="btn-secondary" onClick={() => setEditing(editing === q.id ? null : q.id)}>Editar</button>
                <button className="btn-secondary" onClick={() => act(() => api(`/api/admin/questions/${q.id}/reject`, { method: "POST", json: { replace: true } }), "Pergunta rejeitada e trocada por outra gerada.")}>Rejeitar e trocar</button>
                <button className="btn-secondary" onClick={() => act(() => api(`/api/admin/questions/${q.id}/reject`, { method: "POST", json: { replace: false } }), "Pergunta removida.")}>Remover</button>
              </div>
            )}
            {editing === q.id && <Editor q={q} onSaved={() => { setEditing(null); setMsg({ kind: "success", text: "Pergunta editada. Aprove de novo para publicar." }); load(); }} />}
          </div>
        ))}
      </div>
      {d.rejected.length > 0 && <details className="text-sm muted"><summary>Rejeitadas ({d.rejected.length})</summary><ul className="ml-4 list-disc">{d.rejected.map((r) => <li key={r.id}>{r.statement}</li>)}</ul></details>}
    </div>
  );
}

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <RequireAuth admin><AdminNav /><Review id={id} /></RequireAuth>;
}
