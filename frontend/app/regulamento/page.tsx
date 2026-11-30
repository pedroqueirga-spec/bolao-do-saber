"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Rules = { questions_per_round: number; top_scorer_single_goal_rule: string; total_goals_bands: string; points: { name: string; points: number }[] };

export default function Regulamento() {
  const [r, setR] = useState<Rules | null>(null);
  useEffect(() => { api<Rules>("/api/rules").then(setR).catch(() => {}); }, []);
  const n = r?.questions_per_round ?? 10;
  return (
    <article className="prose-sm max-w-3xl space-y-5 leading-relaxed">
      <h1 className="text-2xl font-bold">Regulamento</h1>
      <section><h2 className="text-lg font-bold">Como funciona</h2>
        <p>A cada rodada do Campeonato Brasileiro Série A são publicadas {n} perguntas diferentes sobre o que vai acontecer naquela rodada. As respostas são corrigidas automaticamente com os dados oficiais registrados no Flashscore, e os pontos se acumulam no campeonato inteiro.</p>
        <p>Quem entra no meio do campeonato começa com 0 pontos e joga a partir da rodada aberta.</p></section>
      <section><h2 className="text-lg font-bold">Prazos</h2>
        <ul className="list-disc pl-5">
          <li>Você pode responder e editar suas respostas até o prazo de cada pergunta.</li>
          <li>Perguntas sobre a rodada inteira travam no início do primeiro jogo da rodada.</li>
          <li>Perguntas sobre um jogo específico travam no início daquele jogo.</li>
          <li>O prazo é controlado pelo horário do servidor, no fuso de Brasília (America/Sao_Paulo).</li>
        </ul></section>
      <section><h2 className="text-lg font-bold">Pontuação</h2>
        <p>Cada pergunta mostra quantos pontos vale. Valores atuais:</p>
        <ul className="list-disc pl-5">{r?.points.map((p) => <li key={p.name}>{p.name}: {p.points} pontos</li>)}</ul>
        <p className="mt-2"><strong>Desempate no ranking:</strong> 1) mais acertos totais; 2) mais acertos de placar exato; 3) data de cadastro mais antiga.</p></section>
      <section><h2 className="text-lg font-bold">O que conta</h2>
        <ul className="list-disc pl-5">
          <li>Vale só o tempo regulamentar mais os acréscimos. O resultado é o oficial registrado no Flashscore.</li>
          <li><strong>Gol:</strong> gol de pênalti conta para o jogador; <strong>gol contra não conta</strong> para o jogador (conta no placar do time beneficiado).</li>
          <li><strong>Expulsão:</strong> cartão vermelho direto ou segundo amarelo (inclusive de quem está no banco).</li>
          <li><strong>Cartões amarelos:</strong> amarelo simples e segundo amarelo.</li>
          <li><strong>Hat-trick:</strong> 3 gols ou mais do mesmo jogador no mesmo jogo.</li>
          <li><strong>Artilheiro da rodada:</strong> em caso de empate no topo, vale qualquer um dos empatados. {r?.top_scorer_single_goal_rule === "void"
            ? "Se ninguém fizer mais de 1 gol, a pergunta é anulada." : "Se ninguém fizer mais de 1 gol, vale qualquer jogador que tenha marcado."}</li>
          <li>Perguntas de escolha com empate no topo (time com mais gols, jogo com mais cartões): vale qualquer um dos empatados.</li>
        </ul></section>
      <section><h2 className="text-lg font-bold">Jogos adiados</h2>
        <ul className="list-disc pl-5">
          <li>Se um jogo não acontece dentro da rodada, a rodada é encerrada sem ele: as perguntas gerais são corrigidas só com os jogos disputados.</li>
          <li>Perguntas sobre aquele jogo específico ficam pendentes. Suas respostas continuam valendo e <strong>não podem ser alteradas</strong>.</li>
          <li>Quando o jogo for disputado, as pendentes são corrigidas e os pontos entram na rodada mais próxima da data em que o jogo aconteceu.</li>
          <li>Se o jogo for cancelado, ou ficar sem data até o fim do campeonato, a pergunta é anulada (ninguém pontua).</li>
        </ul></section>
      <section><h2 className="text-lg font-bold">Correções</h2>
        <p>Os dados de cada jogo são reconferidos 2 horas depois do apito final, para capturar correções de súmula. O organizador pode anular uma pergunta ou corrigir um resultado; nesse caso a pontuação é recalculada e tudo fica registrado.</p></section>
    </article>
  );
}
