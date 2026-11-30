import Link from "next/link";

export function AdminNav() {
  return (
    <nav aria-label="Admin" className="mb-5 flex flex-wrap gap-2 text-sm">
      <Link href="/admin" className="btn-secondary no-underline">Rodadas</Link>
      <Link href="/admin/jogadores" className="btn-secondary no-underline">Jogadores e apelidos</Link>
      <Link href="/admin/modelos" className="btn-secondary no-underline">Modelos de pergunta</Link>
      <Link href="/admin/auditoria" className="btn-secondary no-underline">Auditoria</Link>
    </nav>
  );
}
