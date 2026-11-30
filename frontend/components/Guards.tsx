"use client";
import Link from "next/link";
import { useSession } from "@/lib/session";
import { Alert } from "./Alert";

export function RequireAuth({ children, admin = false }: { children: React.ReactNode; admin?: boolean }) {
  const { user, loading } = useSession();
  if (loading) return <p className="muted">Carregando…</p>;
  if (!user) return <Alert>Você precisa <Link href="/entrar">entrar</Link> para ver esta página.</Alert>;
  if (admin && user.role !== "admin") return <Alert kind="error">Área restrita ao administrador.</Alert>;
  return <>{children}</>;
}

export function Spinner({ label = "Carregando…" }: { label?: string }) {
  return <p role="status" className="muted">{label}</p>;
}
