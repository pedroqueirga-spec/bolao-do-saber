"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { Alert } from "@/components/Alert";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { User } from "@/lib/types";

function Confirm() {
  const token = useSearchParams().get("token") || "";
  const { setUser } = useSession();
  const [state, setState] = useState<{ ok: boolean; msg: string } | null>(null);
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return;
    once.current = true;
    api<{ message: string; user: User }>("/api/auth/verify-email", { method: "POST", json: { token } })
      .then((r) => { setUser(r.user); setState({ ok: true, msg: r.message }); })
      .catch((e) => setState({ ok: false, msg: e.message }));
  }, [token, setUser]);
  if (!state) return <p role="status">Confirmando seu e-mail…</p>;
  return (
    <div className="mx-auto max-w-md space-y-4">
      <Alert kind={state.ok ? "success" : "error"}>{state.msg}</Alert>
      {state.ok && <Link href="/" className="btn-primary no-underline">Ir para a rodada</Link>}
    </div>
  );
}
export default function Page() { return <Suspense><Confirm /></Suspense>; }
