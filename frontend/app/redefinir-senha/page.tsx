"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Alert } from "@/components/Alert";
import { Field, FormError, useSubmit } from "@/components/Form";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

function Reset() {
  const token = useSearchParams().get("token") || "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const { refresh } = useSession();
  const { pending, error, done, run } = useSubmit(async () => {
    if (password !== confirm) throw new Error("As senhas não conferem.");
    const r = await api<{ message: string }>("/api/auth/reset-password", { method: "POST", json: { token, password } });
    await refresh();
    return r;
  });
  if (done) return <div className="mx-auto max-w-md space-y-4"><Alert kind="success">{done.message}</Alert><Link href="/">Voltar ao início</Link></div>;
  return (
    <form onSubmit={run} className="card mx-auto max-w-md space-y-4 p-6">
      <h1 className="text-2xl font-bold">Nova senha</h1>
      <FormError error={error} />
      <Field label="Nova senha" type="password" minLength={8} required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} hint="Mínimo de 8 caracteres." />
      <Field label="Repita a nova senha" type="password" minLength={8} required autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
      <button className="btn-primary w-full" disabled={pending}>Salvar nova senha</button>
    </form>
  );
}
export default function Page() { return <Suspense><Reset /></Suspense>; }
