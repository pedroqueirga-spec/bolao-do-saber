"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Field, FormError, useSubmit } from "@/components/Form";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { User } from "@/lib/types";

export default function Entrar() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { setUser } = useSession();
  const router = useRouter();
  const { pending, error, run } = useSubmit(async () => {
    const r = await api<{ user: User }>("/api/auth/login", { method: "POST", json: { email, password } });
    setUser(r.user);
    router.push(r.user.role === "admin" ? "/admin" : "/");
  });
  return (
    <form onSubmit={run} className="card mx-auto max-w-md space-y-4 p-6" noValidate>
      <h1 className="text-2xl font-bold">Entrar</h1>
      <FormError error={error} />
      <Field label="E-mail" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <Field label="Senha" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
      <button className="btn-primary w-full" disabled={pending}>{pending ? "Entrando…" : "Entrar"}</button>
      <p className="text-sm"><Link href="/esqueci-senha">Esqueci minha senha</Link> · <Link href="/cadastro">Criar conta</Link></p>
    </form>
  );
}
