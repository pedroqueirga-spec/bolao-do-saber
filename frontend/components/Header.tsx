"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { APP_NAME } from "@/lib/format";
import { useSession } from "@/lib/session";

const LINKS = [
  { href: "/", label: "Início" },
  { href: "/ranking", label: "Ranking" },
  { href: "/historico", label: "Meu histórico", auth: true },
  { href: "/regulamento", label: "Regulamento" },
];

export function Header() {
  const { user, setUser } = useSession();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const logout = async () => {
    await api("/api/auth/logout", { method: "POST" }).catch(() => {});
    setUser(null);
    router.push("/");
  };
  const links = LINKS.filter((l) => !l.auth || user);
  return (
    <header className="bg-campo-600 text-white">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3">
        <Link href="/" className="text-lg font-bold no-underline">⚽ {APP_NAME.split(" — ")[0]}</Link>
        <button className="btn sm:hidden" aria-expanded={open} aria-controls="menu-principal" onClick={() => setOpen(!open)}>
          Menu
        </button>
        <nav id="menu-principal" aria-label="Principal"
          className={`${open ? "flex" : "hidden"} absolute left-0 right-0 top-14 z-20 flex-col gap-1 bg-campo-700 p-4 sm:static sm:flex sm:flex-row sm:items-center sm:gap-4 sm:bg-transparent sm:p-0`}>
          {links.map((l) => (
            <Link key={l.href} href={l.href} onClick={() => setOpen(false)}
              aria-current={pathname === l.href ? "page" : undefined}
              className={`rounded px-2 py-1 no-underline hover:bg-white/10 ${pathname === l.href ? "font-bold underline" : ""}`}>
              {l.label}
            </Link>
          ))}
          {user?.role === "admin" && <Link href="/admin" className="rounded px-2 py-1 no-underline hover:bg-white/10">Admin</Link>}
          {user ? (
            <>
              <Link href="/minha-conta" className="rounded px-2 py-1 no-underline hover:bg-white/10">{user.display_name}</Link>
              <button onClick={logout} className="rounded px-2 py-1 text-left hover:bg-white/10">Sair</button>
            </>
          ) : (
            <>
              <Link href="/entrar" className="rounded px-2 py-1 no-underline hover:bg-white/10">Entrar</Link>
              <Link href="/cadastro" className="rounded bg-ouro-400 px-3 py-1 font-semibold text-campo-700 no-underline">Cadastre-se</Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
