# Guia para leigos — colocar o Bolão no ar para o teste da Rodada 38

Tempo total: cerca de 1 hora, quase toda esperando o computador trabalhar.
Custo: o aluguel de um servidor (~R$ 40/mês, dá para cancelar depois do teste).

Você vai precisar de:
- uma conta no **GitHub** (grátis);
- uma conta **Gmail**, para enviar os e-mails do bolão;
- um cartão de crédito ou Pix para alugar o servidor.

---

## Parte 1 — GitHub: onde o código vai ficar (5 min)

1. Entre em **https://github.com** e crie uma conta (ou faça login).
2. Clique no **+** no canto superior direito → **New repository**.
3. Em *Repository name*, escreva `bolao-do-saber`.
4. Marque **Public**. O código não tem nenhuma senha dentro; dá para mudar para privado depois do teste.
5. **Não** marque nenhuma outra opção. Clique em **Create repository**.
6. Mande para o Claude o nome completo, no formato `seu-usuario/bolao-do-saber`. Ele vai enviar o código para lá.

---

## Parte 2 — Gmail: senha para enviar os e-mails (10 min)

O bolão manda e-mails de confirmação de cadastro, de "rodada no ar" e de resultado. Ele vai enviá-los por uma conta Gmail. O ideal é criar uma conta só para isso, por exemplo `bolaodosaber.teste@gmail.com`.

1. Entre na conta Gmail escolhida.
2. Acesse **https://myaccount.google.com/security**.
3. Ative a **Verificação em duas etapas**, se ainda não estiver ativa. O Google exige isso.
4. Acesse **https://myaccount.google.com/apppasswords**.
5. Em "Nome do app", escreva `Bolão` e clique em **Criar**.
6. Vai aparecer uma senha de **16 letras**. **Anote num papel.** Você vai digitá-la no servidor na Parte 4.
   **Não mande essa senha no chat.**

---

## Parte 3 — Alugar o servidor (15 min)

Recomendação: **Hostinger**, que tem site em português e aceita Pix. Evite a DigitalOcean para este teste: ela bloqueia o envio de e-mail em contas novas.

1. Acesse **https://www.hostinger.com.br/vps** e escolha o plano **KVM 2** (2 núcleos, 8 GB). O KVM 1 também serve.
2. Na configuração:
   - **Sistema operacional:** escolha **Ubuntu 24.04** "puro" (sem painel, sem aplicativo).
   - **Localização:** Brasil (São Paulo), se houver.
   - **Senha root:** crie uma senha forte e **anote**. É a senha do servidor.
3. Pague e espere o servidor ficar "Ativo" (alguns minutos).
4. No painel da Hostinger, anote o **endereço IP** do servidor (algo como `191.252.10.20`).

---

## Parte 4 — Instalar o bolão no servidor (30 a 40 min, quase tudo esperando)

### 4.1 Entrar no servidor
No **Windows**, abra o **PowerShell**: clique no menu Iniciar, digite `PowerShell` e aperte Enter. Digite o comando abaixo, trocando o número pelo IP do seu servidor:

```
ssh root@191.252.10.20
```

- Se perguntar *"Are you sure you want to continue connecting"*, digite `yes` e aperte Enter.
- Digite a **senha root** da Parte 3. Ela **não aparece** enquanto você digita; isso é normal. Aperte Enter.
- Quando aparecer algo como `root@...:~#`, você está dentro do servidor.

Se o PowerShell disser que `ssh` não existe, use o **terminal pelo navegador** do painel da Hostinger (botão "Terminal" ou "Console" na página do VPS).

### 4.2 Rodar o instalador
Copie e cole **uma linha só**, trocando `seu-usuario` pelo seu usuário do GitHub:

```
curl -fsSL https://raw.githubusercontent.com/seu-usuario/bolao-do-saber/main/deploy/instalar.sh | bash -s seu-usuario/bolao-do-saber
```

Para colar no PowerShell, clique com o botão direito. Depois aperte Enter.

O instalador vai perguntar 4 coisas:
1. **Seu e-mail:** o que você vai usar para entrar como administrador.
2. **Senha do administrador:** invente uma, com no mínimo 8 caracteres, e anote.
3. **Gmail que vai enviar os e-mails:** o da Parte 2.
4. **Senha de app do Gmail:** as 16 letras da Parte 2.

As senhas não aparecem enquanto você digita; é normal.

Depois disso, **espere**. Vão passar muitas linhas na tela por 15 a 40 minutos. Não feche a janela.

No fim, aparece algo assim:

```
==> Pronto! Abra no navegador: https://191-252-10-20.sslip.io
```

**Esse é o endereço do bolão.** Funciona em qualquer navegador, no computador ou no celular.

Se aparecer uma mensagem em vermelho, `error` ou `failed`, **copie as últimas 30 linhas e mande para o Claude no chat.**

---

## Parte 5 — Publicar a Rodada 38 (10 min)

1. Abra o endereço do bolão e clique em **Entrar**. Use o e-mail e a senha de administrador da Parte 4.
2. Clique em **Admin** e depois em **Rodada 38: Revisar rascunho**. Você também recebe um e-mail avisando que o rascunho está pronto.
3. Leia as 10 perguntas. Para cada uma você pode:
   - **Aprovar**;
   - **Editar** (o texto, os pontos, a regra); depois de editar, aprove de novo;
   - **Rejeitar e trocar** (o sistema sugere outra pergunta).
4. Clique em **Pré-visualizar** para ver como os participantes vão enxergar.
5. Com as 10 aprovadas, clique em **Publicar rodada**.

**Prazo:** as perguntas travam quarta, **02/12, às 21:30**, no início dos jogos. Publique o quanto antes.

---

## Parte 6 — Convidar as 20 pessoas

Mande o endereço por WhatsApp. Exemplo de mensagem:

> Estamos testando o Bolão do Saber! Entre em https://SEU-ENDERECO.sslip.io, clique em **Cadastre-se**, confirme pelo link que chega no seu e-mail (olhe também o spam) e responda às 10 perguntas da última rodada até quarta às 21h30.

Dicas:
- O e-mail de confirmação pode cair no **spam** ou em **Promoções**.
- Cada pessoa pode mudar as respostas até o prazo de cada pergunta.

---

## Parte 7 — Depois dos jogos (quinta-feira)

1. Cerca de 2 horas depois do último jogo, o sistema corrige tudo sozinho e te manda o e-mail **"Conferência da Rodada 38"**.
2. Abra o link, confira o gabarito e clique em **Confirmar e enviar**.
3. Cada participante recebe por e-mail: pontos, gabarito (resposta dele × resposta certa) e ranking.

---

## Se algo der errado

- **O site não abre logo depois de instalar:** espere 2 minutos (o certificado HTTPS está sendo criado) e recarregue.
- **Os e-mails não chegam:**
  - confira o spam;
  - confira se a senha de app do Gmail tem as 16 letras corretas;
  - peça ajuda ao Claude.
- **Ver o que está acontecendo no servidor:** entre por `ssh` como na Parte 4.1 e rode:
  ```
  cd /opt/bolao && docker compose logs --tail=50 app worker
  ```
  Copie a saída e mande para o Claude.
- **Rodar o instalador de novo** (por exemplo, depois de uma correção no código): repita o comando da Parte 4.2. Ele mantém suas configurações e os dados.
