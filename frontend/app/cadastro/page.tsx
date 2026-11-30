"use client";
import Link from "next/link";
import Script from "next/script";
import { useState } from "react";
import { Alert } from "@/components/Alert";
import { Field, FormError, useSubmit } from "@/components/Form";
import { api } from "@/lib/api";

const SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || "";

export default function Cadastro() {
  const [f, setF] = useState({ display_name: "", email: "", password: "", accept_terms: false });
  const set = (k: string, v: string | boolean) => setF({ ...f, [k]: v });
  const { pending, error, done, run } = useSubmit(async () => {
    const tokenEl = document.querySelector<HTMLInputElement>('input[name="cf-turnstile-response"]');
    if (f.password.length < 8) throw new Error("A senha deve ter pelo menos 8 caracteres.");
    if (!f.accept_terms) throw new Error("É preciso aceitar os Termos de Uso e a Política de Privacidade.");
    return api<{ message: string }>("/api/auth/register", { method: "POST", json: { ...f, captcha_token: tokenEl?.value || null } });
  });
  if (done) return <div className="mx-auto max-w-md"><Alert kind="success">{done.message}</Alert></div>;
  return (
    <form onSubmit={run} className="card mx-auto max-w-md space-y-4 p-6" noValidate>
      <h1 className="text-2xl font-bold">Criar conta</h1>
      <FormError error={error} />
      <Field label="Apelido (aparece no ranking)" required minLength={3} maxLength={30} autoComplete="nickname"
        value={f.display_name} onChange={(e) => set("display_name", e.target.value)} hint="3 a 30 caracteres." />
      <Field label="E-mail" type="email" required autoComplete="email" value={f.email} onChange={(e) => set("email", e.target.value)} />
      <Field label="Senha" type="password" required minLength={8} autoComplete="new-password" value={f.password}
        onChange={(e) => set("password", e.target.value)} hint="Mínimo de 8 caracteres." />
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1 h-4 w-4" checked={f.accept_terms} onChange={(e) => set("accept_terms", e.target.checked)} required />
        <span>Li e aceito os <Link href="/termos" target="_blank">Termos de Uso</Link> e a <Link href="/privacidade" target="_blank">Política de Privacidade</Link> (LGPD).</span>
      </label>
      {SITE_KEY && <>
        <Script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer />
        <div className="cf-turnstile" data-sitekey={SITE_KEY} data-language="pt-br" />
      </>}
      <button className="btn-primary w-full" disabled={pending}>{pending ? "Enviando…" : "Criar conta"}</button>
      <p className="text-sm">Já tem conta? <Link href="/entrar">Entrar</Link></p>
    </form>
  );
}
