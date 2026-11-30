export default function Privacidade() {
  return (
    <article className="max-w-3xl space-y-3 leading-relaxed">
      <h1 className="text-2xl font-bold">Política de Privacidade</h1>
      <p className="muted">Modelo inicial — revise com um advogado antes de abrir ao público.</p>
      <h2 className="text-lg font-bold">Dados coletados</h2>
      <p>Apelido, e-mail, senha (guardada apenas como hash argon2), suas respostas e pontuações, data de aceite destes termos. Endereço IP é usado temporariamente para limitar tentativas de login e cadastro.</p>
      <h2 className="text-lg font-bold">Para que usamos</h2>
      <p>Para operar o jogo, montar o ranking (somente o apelido é público) e enviar e-mails de confirmação, senha, novas rodadas e resultados. Não vendemos nem compartilhamos seus dados.</p>
      <h2 className="text-lg font-bold">Seus direitos (LGPD)</h2>
      <p>Em Minha conta você pode baixar seus dados, deixar de receber e-mails não essenciais e excluir sua conta definitivamente, com todas as respostas e pontuações.</p>
      <h2 className="text-lg font-bold">Serviços de terceiros</h2>
      <p>Provedor de e-mail e Cloudflare Turnstile (verificação anti-robô no cadastro).</p>
    </article>
  );
}
