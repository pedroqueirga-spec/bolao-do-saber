"use client";
import { useState } from "react";
import { Alert } from "./Alert";

export function useSubmit<T>(fn: () => Promise<T>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<T | null>(null);
  const run = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setPending(true); setError(null);
    try { setDone(await fn()); } catch (err) { setError((err as Error).message); } finally { setPending(false); }
  };
  return { pending, error, done, run };
}

export function Field({ label, hint, ...props }: React.InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <input className="input" {...props} />
      {hint && <span className="mt-1 block text-xs muted">{hint}</span>}
    </label>
  );
}

export function FormError({ error }: { error: string | null }) {
  return error ? <Alert kind="error">{error}</Alert> : null;
}
