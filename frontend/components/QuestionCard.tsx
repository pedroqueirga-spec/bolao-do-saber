"use client";
import { useId } from "react";
import type { QuestionT } from "@/lib/types";
import { Countdown } from "./Countdown";
import { PlayerPicker } from "./PlayerPicker";

export type AnswerValue = Record<string, unknown>;

const STATE_STYLE: Record<QuestionT["state"], string> = {
  aberta: "bg-campo-100 text-campo-700",
  travada: "bg-gray-200 text-gray-800",
  corrigida: "bg-sky-100 text-sky-900",
  pendente: "bg-amber-100 text-amber-900",
  anulada: "bg-red-100 text-red-900",
};

export function QuestionCard({ q, value, onChange, feedback, readOnly }: {
  q: QuestionT; value: AnswerValue | null | undefined; onChange?: (v: AnswerValue | null) => void;
  feedback?: { ok: boolean; message: string } | null; readOnly?: boolean;
}) {
  const id = useId();
  const open = q.state === "aberta" && !readOnly;
  const set = (v: AnswerValue | null) => onChange?.(v);

  return (
    <article className="card p-4 sm:p-5" aria-labelledby={`${id}-t`}>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        {q.position != null && <span className="font-bold muted">{q.position}.</span>}
        <span className={`badge ${STATE_STYLE[q.state]}`}>{q.state_label}</span>
        <span className="badge bg-ouro-400/30 text-amber-900 dark:text-ouro-400">{q.points} pts</span>
        {q.state === "aberta" && q.seconds_to_lock != null && (
          <span className="ml-auto"><Countdown seconds={q.seconds_to_lock} label="Trava em" /></span>
        )}
        {q.state !== "aberta" && q.lock_local && <span className="ml-auto muted">Travou em {q.lock_local}</span>}
      </div>
      <h3 id={`${id}-t`} className="mb-3 text-lg font-semibold">{q.statement}</h3>

      {open ? (
        <AnswerInput q={q} value={value} set={set} labelId={`${id}-t`} />
      ) : (
        <p className="text-sm"><span className="muted">Sua resposta: </span><strong>{q.my_answer_display || "—"}</strong></p>
      )}

      {q.state === "corrigida" && (
        <p className="mt-2 text-sm">
          <span className="muted">Resposta certa: </span><strong>{q.correct_display}</strong>{" "}
          {q.my_correct ? <span className="font-bold text-campo-600">✔ +{q.my_points} pts</span>
            : q.my_answer_display ? <span className="font-bold text-red-700">✘ 0 pts</span> : null}
        </p>
      )}
      {q.state === "anulada" && <p className="mt-2 text-sm muted">Pergunta anulada{q.void_reason ? `: ${q.void_reason}` : ""}. Ninguém pontua.</p>}
      {q.state === "pendente" && <p className="mt-2 text-sm muted">O jogo foi adiado. Sua resposta continua valendo; os pontos entram na rodada mais próxima da nova data.</p>}
      {feedback && <p role="status" className={`mt-2 text-sm font-semibold ${feedback.ok ? "text-campo-600" : "text-red-700"}`}>{feedback.message}</p>}

      <details className="mt-3 text-sm">
        <summary className="cursor-pointer muted">Regra desta pergunta</summary>
        <p className="mt-1">{q.rule_text}</p>
        {q.matches.length > 0 && <p className="mt-1 muted">Jogo: {q.matches.map((m) => `${m.label} (${m.kickoff_local})`).join("; ")}</p>}
      </details>
    </article>
  );
}

function AnswerInput({ q, value, set, labelId }: { q: QuestionT; value: AnswerValue | null | undefined;
  set: (v: AnswerValue | null) => void; labelId: string }) {
  const v = value ?? q.my_answer ?? null;
  if (q.answer_type === "yes_no" || q.answer_type === "choice") {
    const many = (q.options?.length ?? 0) > 4;
    if (many) {
      return (
        <select className="input" aria-labelledby={labelId} value={(v?.choice as string) ?? ""}
          onChange={(e) => set(e.target.value ? { choice: e.target.value } : null)}>
          <option value="">Escolha…</option>
          {q.options!.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      );
    }
    return (
      <div role="radiogroup" aria-labelledby={labelId} className="flex flex-wrap gap-2">
        {q.options!.map((o) => {
          const checked = v?.choice === o.value;
          return (
            <label key={o.value} className={`btn-secondary cursor-pointer ${checked ? "!border-campo-600 !bg-campo-600 !text-white" : ""}`}>
              <input type="radio" className="sr-only" name={`q${q.id}`} value={o.value} checked={checked}
                onChange={() => set({ choice: o.value })} />
              {o.label}
            </label>
          );
        })}
      </div>
    );
  }
  if (q.answer_type === "number") {
    const max = q.max ?? 10;
    return (
      <select className="input max-w-40" aria-labelledby={labelId} value={v?.number != null ? String(v.number) : ""}
        onChange={(e) => set(e.target.value === "" ? null : { number: Number(e.target.value) })}>
        <option value="">Escolha…</option>
        {Array.from({ length: max - (q.min ?? 0) + 1 }, (_, i) => i + (q.min ?? 0)).map((n) =>
          <option key={n} value={n}>{n}</option>)}
      </select>
    );
  }
  if (q.answer_type === "score") {
    const h = (v?.home as number | undefined) ?? "";
    const a = (v?.away as number | undefined) ?? "";
    const upd = (k: "home" | "away", val: string) => {
      const next = { home: h, away: a, [k]: val === "" ? "" : Math.max(0, Math.min(20, Number(val))) };
      set(next.home === "" || next.away === "" ? { ...next, incomplete: true } : { home: next.home, away: next.away });
    };
    return (
      <div className="flex items-end gap-3" role="group" aria-labelledby={labelId}>
        <label className="flex-1"><span className="label">{q.home ?? "Mandante"}</span>
          <input className="input text-center text-xl" type="number" inputMode="numeric" min={0} max={20}
            value={h as number | string} onChange={(e) => upd("home", e.target.value)} /></label>
        <span className="pb-3 text-xl font-bold" aria-hidden>x</span>
        <label className="flex-1"><span className="label">{q.away ?? "Visitante"}</span>
          <input className="input text-center text-xl" type="number" inputMode="numeric" min={0} max={20}
            value={a as number | string} onChange={(e) => upd("away", e.target.value)} /></label>
      </div>
    );
  }
  if (q.answer_type === "player") {
    const pid = (v?.player_id as number | undefined) ?? null;
    return <PlayerPicker labelId={labelId} value={pid}
      valueLabel={value === undefined ? q.my_answer_display : (v?.label as string | undefined)}
      onChange={(p) => set(p ? { player_id: p.id, label: `${p.name}${p.team ? ` (${p.team})` : ""}` } : null)} />;
  }
  return null;
}
