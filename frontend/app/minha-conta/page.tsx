"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert } from "@/components/Alert";
import { Field, FormError, useSubmit } from "@/components/Form";
import { RequireAuth } from "@/components/Guards";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { User } from "@/lib/types";

function Conta() {
  const { user, setUser } = useSession();
  const router = useRouter();
  const [msg, setMsg] = useState<string | null>(null);
  const [pwd, setPwd] = useState("");
  const [confirm, setConfirm] = useState("");
  const toggle = async () => {
    const r = await api<{ user: User }>("/api/me/preferences", { method: "PATCH", json: { marketing_opt_in: !user!.marketing_opt_in } });
    setUser(r.user);
    setMsg(r.user.marketing_opt_in ? "Você voltará a receber os avisos de rodada e resultados." : "Você não receberá mais avisos de rodada e resultados.");
  };
  const resend = async () => {
    const r = await api<{ message: string }>("/api/auth/resend-verification", { method: "POST" }).catch((e) => ({ message: e.message }));
    setMsg(r.message);
  };
  const exportData = async () => {
    const data = await api("/api/me/export");
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: "meus-dados-bolao.json" });
    a.click(); URL.revokeObjectURL(url);
  };
  const del = useSubmit(async () => {
    await api("/api/me", { method: "DELETE", json: { password: pwd, confirm } });
    setUser(null);
    router.push("/");
  });
  if (!user) return null;
  return (
    <div className="max-w-2xl space-y-6">
      <h1 className="text-2xl font-bold">Minha conta</h1>
      {msg && <Alert kind="success">{msg}</Alert>}
      <section className="card space-y-2 p-5">
        <p><span className="muted">Apelido:</span> <strong>{user.display_name}</strong></p>
        <p><span className="muted">E-mail:</span> {user.email} {user.email_verified ? "✔ confirmado" : <button className="btn-secondary ml-2" onClick={resend}>Reenviar confirmação</button>}</p>
      </section>
      <section className="card space-y-3 p-5">
        <h2 className="text-lg font-bold">E-mails</h2>
        <label className="flex items-center gap-3">
          <input type="checkbox" className="h-5 w-5" checked={user.marketing_opt_in} onChange={toggle} />
          Receber avisos de novas rodadas e resultados
        </label>
        <p className="text-sm muted">E-mails essenciais (confirmação, senha, exclusão de conta) são sempre enviados.</p>
      </section>
      <section className="card space-y-3 p-5">
        <h2 className="text-lg font-bold">Seus dados (LGPD)</h2>
        <button className="btn-secondary" onClick={exportData}>Baixar meus dados</button>
      </section>
      <form onSubmit={del.run} className="card space-y-3 border-red-300 p-5">
        <h2 className="text-lg font-bold text-red-800 dark:text-red-300">Excluir conta</h2>
        <p className="text-sm">Remove definitivamente seu cadastro, suas respostas e pontuações. Não dá para desfazer.</p>
        <FormError error={del.error} />
        <Field label="Sua senha" type="password" required value={pwd} onChange={(e) => setPwd(e.target.value)} autoComplete="current-password" />
        <Field label='Digite EXCLUIR para confirmar' required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        <button className="btn-danger" disabled={del.pending}>Excluir minha conta</button>
      </form>
    </div>
  );
}
export default function Page() { return <RequireAuth><Conta /></RequireAuth>; }
