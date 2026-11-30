"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { RoundPayload } from "@/lib/types";
import { Alert } from "./Alert";
import { Countdown } from "./Countdown";
import { Spinner } from "./Guards";
import { type AnswerValue, QuestionCard } from "./QuestionCard";

type Result = { question_id: number; ok: boolean; message: string };

export function RoundView({ number }: { number?: number }) {
  const { user } = useSession();
  const [data, setData] = useState<RoundPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Record<number, AnswerValue | null>>({});
  const [feedback, setFeedback] = useState<Record<number, Result>>({});
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api<RoundPayload>(number ? `/api/rounds/${number}` : "/api/rounds/current"));
    } catch (e) { setError((e as Error).message); }
  }, [number]);
  useEffect(() => { load(); }, [load, user?.id]);

  if (error) return <Alert kind="error">{error}</Alert>;
  if (!data) return <Spinner />;
  if (!data.round) return <Alert>O campeonato ainda não tem rodadas cadastradas.</Alert>;

  const r = data.round;
  const dirty = Object.entries(draft).filter(([, v]) => v && !v.incomplete);
  const anyOpen = data.questions.some((q) => q.state === "aberta");

  const save = async () => {
    setSaving(true); setNotice(null);
    try {
      const res = await api<{ results: Result[]; message: string }>("/api/answers", {
        method: "POST",
        json: { answers: dirty.map(([qid, v]) => {
          const { label: _l, ...value } = v as AnswerValue;
          void _l;
          return { question_id: Number(qid), value };
        }) },
      });
      setFeedback(Object.fromEntries(res.results.map((x) => [x.question_id, x])));
      setNotice(res.message);
      setDraft({});
      await load();
    } catch (e) { setNotice((e as Error).message); }
    finally { setSaving(false); }
  };

  return (
    <section aria-labelledby="titulo-rodada">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 id="titulo-rodada" className="text-2xl font-bold">Rodada {r.number}</h1>
          <p className="muted">{r.status_label} · 1º jogo: {r.first_kickoff_local}</p>
        </div>
        {anyOpen && <Countdown seconds={r.seconds_to_first_kickoff} label="Perguntas da rodada travam em" />}
      </div>
      {data.my_points != null && <Alert kind="success">Você fez <strong>{data.my_points} pontos</strong> nesta rodada{data.my_rank ? ` (${data.my_rank}º lugar)` : ""}.</Alert>}
      {data.questions.length === 0 && <Alert>As perguntas desta rodada ainda não foram publicadas. Volte em breve!</Alert>}
      {anyOpen && !user && <div className="mb-4"><Alert>Para responder, <Link href="/entrar">entre</Link> ou <Link href="/cadastro">cadastre-se</Link>.</Alert></div>}
      {anyOpen && user && !user.email_verified && <div className="mb-4"><Alert kind="warn">Confirme seu e-mail para poder jogar (veja sua caixa de entrada).</Alert></div>}

      <div className="mt-4 space-y-4">
        {data.questions.map((q) => (
          <QuestionCard key={q.id} q={q} value={draft[q.id]} readOnly={!user || !user.email_verified}
            onChange={(v) => setDraft((d) => ({ ...d, [q.id]: v }))} feedback={feedback[q.id]} />
        ))}
      </div>

      {anyOpen && user?.email_verified && (
        <div className="sticky bottom-0 mt-6 -mx-4 border-t border-[var(--border)] bg-[var(--bg)]/95 px-4 py-3 backdrop-blur">
          <div className="flex flex-wrap items-center gap-3">
            <button className="btn-primary" onClick={save} disabled={saving || dirty.length === 0}>
              {saving ? "Salvando…" : `Salvar respostas${dirty.length ? ` (${dirty.length})` : ""}`}
            </button>
            <span className="text-sm muted">Você pode editar até o prazo de cada pergunta.</span>
            {notice && <span role="status" className="text-sm font-semibold">{notice}</span>}
          </div>
        </div>
      )}
    </section>
  );
}
