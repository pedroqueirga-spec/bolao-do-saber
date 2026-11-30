"use client";
import { useState } from "react";
import { AdminNav } from "@/components/AdminNav";
import { Alert } from "@/components/Alert";
import { RequireAuth } from "@/components/Guards";
import { api } from "@/lib/api";
import type { PlayerT } from "@/lib/types";

type P = PlayerT & { aliases: { id: number; alias: string }[] };

function Jogadores() {
  const [q, setQ] = useState("");
  const [list, setList] = useState<P[]>([]);
  const [alias, setAlias] = useState<Record<number, string>>({});
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const search = async (e?: React.FormEvent) => {
    e?.preventDefault();
    try { setList((await api<{ results: P[] }>(`/api/admin/players?q=${encodeURIComponent(q)}`)).results); }
    catch (err) { setMsg({ kind: "error", text: (err as Error).message }); }
  };
  const add = async (p: P) => {
    try { await api(`/api/admin/players/${p.id}/aliases`, { method: "POST", json: { alias: alias[p.id] } });
      setMsg({ kind: "success", text: `Apelido adicionado a ${p.name}.` }); setAlias({ ...alias, [p.id]: "" }); search(); }
    catch (err) { setMsg({ kind: "error", text: (err as Error).message }); }
  };
  const remove = async (id: number) => { await api(`/api/admin/aliases/${id}`, { method: "DELETE" }); search(); };
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Jogadores e apelidos</h1>
      <p className="muted text-sm">Ex.: cadastre "Hulk" ↔ "Givanildo Vieira de Sousa". Apelidos valem como correspondência exata nas respostas.</p>
      {msg && <Alert kind={msg.kind}>{msg.text}</Alert>}
      <form onSubmit={search} className="flex gap-2"><input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar jogador" aria-label="Buscar jogador" /><button className="btn-primary">Buscar</button></form>
      {list.map((p) => (
        <div key={p.id} className="card p-4">
          <p className="font-semibold">{p.name} <span className="muted text-sm">{p.team} · {p.position}{!p.active && " · fora do elenco"}</span></p>
          <ul className="mt-1 flex flex-wrap gap-2 text-sm">{p.aliases.map((a) => <li key={a.id} className="badge bg-campo-50 text-campo-700">{a.alias} <button aria-label={`Remover apelido ${a.alias}`} className="ml-1" onClick={() => remove(a.id)}>×</button></li>)}</ul>
          <div className="mt-2 flex gap-2"><input className="input" placeholder="Novo apelido" aria-label={`Novo apelido para ${p.name}`} value={alias[p.id] ?? ""} onChange={(e) => setAlias({ ...alias, [p.id]: e.target.value })} />
            <button className="btn-secondary" onClick={() => add(p)} disabled={!alias[p.id]}>Adicionar</button></div>
        </div>))}
    </div>
  );
}
export default function Page() { return <RequireAuth admin><AdminNav /><Jogadores /></RequireAuth>; }
