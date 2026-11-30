"use client";
import { useEffect, useState } from "react";
import { AdminNav } from "@/components/AdminNav";
import { RequireAuth } from "@/components/Guards";
import { api } from "@/lib/api";

type A = { id: number; when: string; actor: string; action: string; entity: string; entity_id: string | null; before: unknown; after: unknown; note: string | null };

function Auditoria() {
  const [items, setItems] = useState<A[]>([]);
  useEffect(() => { api<{ items: A[] }>("/api/admin/audit?limit=200").then((r) => setItems(r.items)); }, []);
  return (
    <div className="space-y-2">
      <h1 className="text-2xl font-bold">Log de auditoria</h1>
      {items.map((a) => (
        <details key={a.id} className="card p-3 text-sm">
          <summary className="cursor-pointer"><strong>{new Date(a.when).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" })}</strong> · {a.actor} · {a.action} · {a.entity} #{a.entity_id}</summary>
          {a.note && <p className="mt-1">{a.note}</p>}
          <pre className="mt-2 overflow-x-auto text-xs">{JSON.stringify({ antes: a.before, depois: a.after }, null, 2)}</pre>
        </details>))}
    </div>
  );
}
export default function Page() { return <RequireAuth admin><AdminNav /><Auditoria /></RequireAuth>; }
