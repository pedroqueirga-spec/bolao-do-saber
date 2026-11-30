import { APP_NAME } from "@/lib/format";

export default function Termos() {
  return (
    <article className="max-w-3xl space-y-3 leading-relaxed">
      <h1 className="text-2xl font-bold">Termos de Uso</h1>
      <p className="muted">Modelo inicial — revise com um advogado antes de abrir ao público.</p>
      <p>O {APP_NAME} é um jogo gratuito de palpites sobre o Campeonato Brasileiro Série A, sem apostas e sem prêmios em dinheiro.</p>
      <p>Cada pessoa pode ter uma única conta. Apelidos ofensivos podem ser alterados ou removidos. É proibido automatizar respostas ou tentar burlar os prazos.</p>
      <p>Os resultados oficiais são os registrados no Flashscore. O organizador pode anular perguntas ou corrigir resultados em caso de erro, com recálculo da pontuação e registro de auditoria.</p>
      <p>O regulamento completo está na página Regulamento e faz parte destes termos.</p>
    </article>
  );
}
