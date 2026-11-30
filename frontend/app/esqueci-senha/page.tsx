"use client";
import { useState } from "react";
import { Alert } from "@/components/Alert";
import { Field, FormError, useSubmit } from "@/components/Form";
import { api } from "@/lib/api";

export default function Esqueci() {
  const [email, setEmail] = useState("");
  const { pending, error, done, run } = useSubmit(() =>
    api<{ message: string }>("/api/auth/forgot-password", { method: "POST", json: { email } }));
  if (done) return <div className="mx-auto max-w-md"><Alert kind="success">{done.message}</Alert></div>;
  return (
    <form onSubmit={run} className="card mx-auto max-w-md space-y-4 p-6">
      <h1 className="text-2xl font-bold">Esqueci minha senha</h1>
      <p className="text-sm muted">Enviaremos um link de uso único, válido por 60 minutos.</p>
      <FormError error={error} />
      <Field label="E-mail" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
      <button className="btn-primary w-full" disabled={pending}>Enviar link</button>
    </form>
  );
}
