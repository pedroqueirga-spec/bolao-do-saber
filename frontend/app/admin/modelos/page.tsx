"use client";
import { useEffect, useState } from "react";
import { AdminNav } from "@/components/AdminNav";
import { RequireAuth } from "@/components/Guards";
import { api } from "@/lib/api";

type T = { key: string; name: string; answer_type: string; default_points: number; enabled: boolean };

function Modelos() {
  const [list, setList] = useState<T[]>([]);
  const load = () => api<{ templates: T[] }>("/api/admin/templates").then((r) => setList(r.templates));
  useEffect(() => { load(); }, []);
  const upd = async (key: string, body: Partial<T>) => { await api(`/api/admin/templates/${key}`, { method: "PATCH", json: body }); load(); };
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-bold">Modelos de pergunta</h1>
      <p className="muted text-sm">Pontos padrão e quais modelos o gerador pode usar. Novos modelos são criados no código (veja o README).</p>
      {list.map((t) => (
        <div key={t.key} className="card flex flex-wrap items-center gap-3 p-3">
          <label className="flex items-center gap-2"><input type="checkbox" className="h-5 w-5" checked={t.enabled} onChange={() => upd(t.key, { enabled: !t.enabled })} /> <span className="font-semibold">{t.name}</span></label>
          <span className="muted text-sm">{t.key}</span>
          <label className="ml-auto flex items-center gap-2 text-sm">Pontos <input className="input w-20" type="number" min={1} max={100} defaultValue={t.default_points}
            onBlur={(e) => Number(e.target.value) !== t.default_points && upd(t.key, { default_points: Number(e.target.value) })} /></label>
        </div>))}
    </div>
  );
}
export default function Page() { return <RequireAuth admin><AdminNav /><Modelos /></RequireAuth>; }
