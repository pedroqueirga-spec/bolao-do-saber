import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { Header } from "@/components/Header";
import { APP_NAME } from "@/lib/format";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

export const metadata: Metadata = { title: APP_NAME, description: "Quiz aberto sobre o Campeonato Brasileiro Série A: palpites a cada rodada, correção automática e ranking." };
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0b6b3a" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body className="min-h-screen font-sans antialiased">
        <a href="#conteudo" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-ouro-400 focus:px-3 focus:py-2 focus:text-black">
          Pular para o conteúdo
        </a>
        <SessionProvider>
          <Header />
          <main id="conteudo" className="mx-auto max-w-5xl px-4 py-6">{children}</main>
          <footer className="mx-auto max-w-5xl px-4 pb-10 pt-4 text-sm muted">
            <nav aria-label="Rodapé" className="flex flex-wrap gap-4">
              <Link href="/regulamento">Regulamento</Link>
              <Link href="/termos">Termos de Uso</Link>
              <Link href="/privacidade">Política de Privacidade</Link>
            </nav>
            <p className="mt-2">Dados dos jogos: Flashscore. Horários de Brasília.</p>
          </footer>
        </SessionProvider>
      </body>
    </html>
  );
}
