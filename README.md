# Bolão do Saber — Quiz do Brasileirão

Quiz aberto ao público sobre o Campeonato Brasileiro Série A. A cada rodada são publicadas
10 perguntas diferentes sobre o que vai acontecer em campo. As respostas são corrigidas
automaticamente com os dados reais do Flashscore e a pontuação se acumula num ranking geral.

O nome é configurável (`APP_NAME` no `.env`).

---

## Sumário

1. [Arquitetura](#arquitetura)
2. [Instalação (desenvolvimento)](#instalação-desenvolvimento)
3. [Primeira carga de dados](#primeira-carga-de-dados)
4. [Deploy em produção](#deploy-em-produção)
5. [Operação semanal — o que você faz a cada rodada](#operação-semanal)
6. [Modo simulação](#modo-simulação)
7. [Regras importantes](#regras-importantes)
8. [Testes](#testes)
9. [Manutenção e extensão](#manutenção-e-extensão)
10. [Limitações conhecidas](#limitações-conhecidas)

---

## Arquitetura

```
 navegador ──► web (Next.js :3000) ──/api──► app (FastAPI :8080) ──► db (PostgreSQL 16 + pg_trgm)
                                                 │      ▲
                                                 ▼      │
                         scheduler (Celery Beat) ──► redis ◄── worker (Celery)
                                                                   │
                                     flashscore-scraper (:8000) ◄──┘   e-mail (SMTP/SES/Resend)
```

| Serviço | Função |
|---|---|
| `web` | Next.js + Tailwind. Telas públicas e painel admin. Repassa `/api` ao backend, então o cookie de sessão fica no mesmo domínio. |
| `app` | API FastAPI. Roda as migrações (Alembic) ao subir. |
| `worker` | Jobs: sincronização, correção, envio de e-mails. |
| `scheduler` | Agenda (Celery Beat). |
| `db` | PostgreSQL 16 com `pg_trgm` e `unaccent`. Também cria o banco `bolao_simulacao`. |
| `redis` | Fila dos jobs e rate limiting. |
| `flashscore-scraper` | [omkarcloud/flashscore-scraper](https://github.com/omkarcloud/flashscore-scraper), fixado num commit (`scraper/Dockerfile`). |
| `mailpit` | Só em dev (`--profile dev`). Caixa de e-mail de teste em http://localhost:8025. |

### Código

```
backend/app/
  integrations/flashscore/  client.py (cache em banco, retry, timeout, logs), adapter.py (ÚNICO lugar que
                            conhece o JSON do scraper), replay.py (respostas gravadas), fixtures/ (dados reais)
  domain/                   regras puras: facts.py (definições oficiais), templates/ (12 modelos),
                            generator.py, player_match.py, rounds.py (rodada efetiva)
  services/                 sync, generation, review, answers, closing, postponed, scoring, corrections,
                            emails (fila outbox), simulation
  api/                      auth, players, play, public, admin
  tasks/                    Celery (jobs agendados)
frontend/                   Next.js (app/, components/, tests/, e2e/)
```

### Endpoints do Flashscore usados

| Endpoint | Para quê |
|---|---|
| `/tournaments/details` | IDs da temporada atual (`/football/brazil/serie-a/`). |
| `/tournaments/fixtures`, `/tournaments/results` | Calendário da temporada (com o campo `round`), paginado. A paginação repete jogos; o adapter remove as duplicatas. |
| `/tournaments/standings` | Conferência dos 20 clubes. |
| `/tournaments/top-scorers` | Artilharia (só quando ainda não temos os eventos da temporada). |
| `/matches?date=` | Polling barato na janela de jogo. |
| `/matches/summary` | **Eventos**: gols, pênaltis, gol contra, cartões, VAR. É a base da correção. |
| `/teams/squad` | Elencos (autocomplete e matching de jogadores). |
| `/players/details` | Nome completo, posição, foto. |

**Comportamentos descobertos nos dados reais** (todos tratados e testados no adapter):
- **Gol de pênalti** vem como `Penalty Awarded` com placar parcial; sem placar parcial é pênalti perdido.
- **Gol contra:** `team` indica o lado beneficiado.
- **Vermelho para quem está no banco** também é registrado.
- **Códigos de status:** 4 = adiado, 5 = cancelado, 36 = interrompido, 37 = abandonado, 54 = W.O.

---

## Instalação (desenvolvimento)

Pré-requisitos: Docker + Docker Compose.

1. Copie o arquivo de exemplo:

   ```bash
   cp .env.example .env
   ```

2. Edite o `.env`. No mínimo: `SECRET_KEY` (gere com o comando abaixo), `POSTGRES_PASSWORD` e `ADMIN_EMAIL`. Em dev, deixe `EMAIL_PROVIDER=smtp` e `SMTP_HOST=mailpit`.

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

3. Suba tudo, incluindo o Mailpit:

   ```bash
   make up-dev
   ```

4. Acesse:
   - site: http://localhost:3000
   - e-mails de teste: http://localhost:8025

### Sem Docker (para desenvolver)

```bash
cd backend && python -m venv ../.venv && . ../.venv/bin/activate
```

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

```bash
DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/bolao alembic upgrade head
```

```bash
uvicorn app.main:app --reload --port 8080
```

```bash
cd frontend && npm install && npm run dev
```

---

## Primeira carga de dados

1. Clubes, temporada, modelos de pergunta e elencos dos 20 clubes:

   ```bash
   make seed
   ```

2. Calendário e eventos de todos os jogos já disputados (alguns minutos). A artilharia usada nas perguntas sai daqui:

   ```bash
   make backfill
   ```

3. O único administrador (você):

   ```bash
   make admin EMAIL=voce@exemplo.com.br
   ```

`make seed` confere os clubes do seed contra a classificação do Flashscore e avisa se algo mudou, por exemplo numa nova temporada.

---

## Deploy em produção

1. **Servidor:** uma VPS com Docker (2 vCPU / 4 GB é suficiente para começar).
2. **Domínio e HTTPS:** coloque um proxy reverso na frente do serviço `web` (porta 3000). Com o Caddy, por exemplo:
   ```
   bolao.exemplo.com.br {
       reverse_proxy localhost:3000
   }
   ```
   O `app` (API) não publica porta: o acesso público passa pelo `web`.
3. **`.env` de produção:**
   - `APP_ENV=production`;
   - `PUBLIC_BASE_URL` e `API_BASE_URL` com o seu domínio;
   - `SECRET_KEY` forte;
   - provedor de e-mail:
     - **Amazon SES:** `EMAIL_PROVIDER=ses`, mais `SMTP_HOST=email-smtp.sa-east-1.amazonaws.com`, `SMTP_PORT=587`, `SMTP_TLS=true` e as credenciais SMTP do SES;
     - **Resend:** `EMAIL_PROVIDER=resend` e `RESEND_API_KEY`;
   - CAPTCHA: `TURNSTILE_SITE_KEY` e `TURNSTILE_SECRET_KEY` (Cloudflare Turnstile, gratuito). **A API não sobe em produção sem o CAPTCHA configurado.**
4. **Domínio de e-mail:** configure SPF, DKIM e DMARC no provedor, senão os e-mails caem no spam.
5. **Subir:**

   ```bash
   make up
   ```

   Depois rode `make seed`, `make backfill` e `make admin EMAIL=...`.
6. **Backup diário do banco:** crie um cron no servidor:
   ```
   0 4 * * * cd /caminho/bolao-do-saber && docker compose exec -T db pg_dump -U bolao bolao | gzip > /backups/bolao-$(date +\%F).sql.gz
   ```
7. **Textos legais:** revise as páginas **Termos de Uso** e **Política de Privacidade** (`frontend/app/termos`, `frontend/app/privacidade`) com um advogado antes de abrir ao público. São modelos iniciais.

### Configurações principais (`.env`)

| Variável | Padrão | O que faz |
|---|---|---|
| `DRAFT_DAYS_BEFORE_FIRST_MATCH` | 5 | Dias antes do 1º jogo em que o rascunho é gerado. |
| `APPROVAL_REMINDER_HOURS_BEFORE` | 24 | Horas antes do 1º jogo para o lembrete, se não publicada. |
| `STABILITY_RECHECK_HOURS` | 2 | Reconferência depois do apito final. |
| `RESULTS_AUTO_SEND_HOURS` | 0 | 0 = resultados só saem após o seu "Confirmar e enviar". >0 = envio automático após X horas sem ação. |
| `DEFAULT_POINTS` / `EXACT_SCORE_POINTS` | 10 / 25 | Pontos padrão (cada modelo pode ser ajustado no painel). |
| `TOP_SCORER_SINGLE_GOAL_RULE` | `any_scorer` | Se ninguém fizer mais de 1 gol: vale qualquer autor (`any_scorer`) ou anula (`void`). |
| `TOTAL_GOALS_BANDS` | `0-15,16-20,21-25,26+` | Faixas da pergunta de total de gols. |
| `EMAIL_RATE_PER_SECOND` | 5 | Limite de envio do provedor. |
| `HISTORY_ROUNDS_NO_REPEAT` | 3 | Rodadas consideradas no histórico anti-repetição. |

---

## Operação semanal

O sistema faz quase tudo sozinho. **Você só aprova e confirma.**

| Quando | O sistema faz | Você faz |
|---|---|---|
| ~5 dias antes do 1º jogo | Gera o rascunho com 10 perguntas e manda o e-mail **"Rascunho da Rodada X pronto para revisão"**. | Abre o link → **Admin → Rodada X**. |
| Revisão | — | Para cada pergunta: **Aprovar**, **Editar** (enunciado, rótulos, pontos, regra; editar volta para rascunho), **Rejeitar e trocar** (o sistema gera outra) ou **Criar pergunta manual** (escolhe modelo e variante). **Pré-visualizar**, depois **Publicar rodada**. O botão só ativa com exatamente 10 aprovadas. |
| Se não publicar até 24h antes | Manda um **lembrete**. **Nunca publica sozinho.** | Publica (ou não; nesse caso não há perguntas nessa rodada). |
| Ao publicar | E-mail **"As perguntas da Rodada X estão no ar"** para todos os participantes confirmados. | — |
| Durante os jogos | Sincroniza a cada 2 min; trava cada pergunta no horário certo. | — |
| 2h após o último jogo | Reconfere as súmulas, corrige tudo, calcula a pontuação e manda a **conferência** (gabarito). | Abre **Conferência**, confere o gabarito e, se preciso, **Corrigir gabarito** ou **Anular** (com recálculo automático e log). Clica **Confirmar e enviar**. |
| Após confirmar | Envia a cada participante: pontos, gabarito (resposta dele × certa), acumulado, posição, variação e top 10. | — |
| Jogo adiado | E-mail **"Jogo adiado na Rodada X"**. | Normalmente nada (a regra é automática). Se quiser, **anula** ou **redireciona** a pendente no painel. |

Outras tarefas, quando quiser:
- **Admin → Jogadores e apelidos:** cadastre apelidos (ex.: "Hulk" ↔ "Givanildo Vieira de Sousa").
- **Admin → Modelos de pergunta:** ligue/desligue modelos e ajuste os pontos padrão.
- **Admin → Auditoria:** tudo o que foi aprovado, editado, anulado ou corrigido, com quem e quando.

---

## Modo simulação

Roda uma **rodada passada completa** num banco separado (`bolao_simulacao`, recriado a cada execução), com relógio simulado. Etapas:
1. gerar o rascunho;
2. aprovar e publicar;
3. participantes fictícios respondem (prazos validados);
4. reconferência 2h após o apito;
5. fechar e corrigir;
6. conferência;
7. **enviar os e-mails para uma caixa de teste**.

```bash
make simulate ROUND=37
```

Com jogo adiado (`POSTPONE=auto` escolhe um jogo que tenha pergunta específica):

```bash
make simulate ROUND=37 POSTPONE=auto USERS=30
```

Sem Docker, com as respostas gravadas (sem scraper):

```bash
cd backend && python -m app.cli.manage simulate --round 37 --offline --postpone auto
```

- Os e-mails vão para `SIMULATION_INBOX` com "+" (`caixa+torcedor01@...`). Em dev, todos aparecem no Mailpit.
- O admin da simulação usa o mesmo e-mail da caixa de teste, com a senha `Simulacao#2026`.

Exemplo real (Rodada 37 de 2026, com adiamento simulado):

```
3. [21/11/2026 20:01] Rascunho gerado (10 perguntas) e e-mail enviado ao admin.
4. [21/11/2026 21:01] 20 participantes fictícios criados; 10 perguntas aprovadas e rodada publicada
5. [21/11/2026 22:01] 182 respostas registradas (prazos validados pelo servidor).
6. Simulando ADIAMENTO de Coritiba x Flamengo: o jogo sai da rodada.
7. [29/11/2026 23:37] Reconferência 2h após o apito final: 8 jogo(s) estável(is).
8. Rodada fechada e corrigida. Gabarito enviado ao admin para conferência:
      1. Qual jogador fará mais gols nesta rodada?  ->  Neymar (Santos), Jonathan Calleri (São Paulo) (2 gols)
      3. Quantos gols a rodada terá no total?  ->  21 a 25 (23 gols)
     10. O líder (Flamengo) vencerá seu jogo?  ->  Pendente (jogo adiado)
     Remarcado para 02/12/2026 23:30 e disputado: 1 pendente(s) corrigida(s); pontos creditados na(s) rodada(s) [38]
9. Admin clicou em "Confirmar e enviar": 20 e-mail(s) de resultado na fila.
```

---

## Regras importantes

O regulamento completo está em `/regulamento`. Os pontos centrais:

- **Prazo:**
  - perguntas sobre a rodada inteira travam no 1º jogo da rodada;
  - perguntas sobre um jogo travam no início desse jogo;
  - o prazo é sempre validado no servidor, no fuso `America/Sao_Paulo`.
- **O que conta:**
  - só o tempo regulamentar + acréscimos;
  - gol contra **não** conta para o jogador; pênalti conta;
  - expulsão = vermelho direto ou segundo amarelo, inclusive no banco;
  - resultado oficial = Flashscore.
- **Desempate:** 1) mais acertos; 2) mais placares exatos; 3) cadastro mais antigo.
- **Jogos adiados** (regra definida por você):
  - A rodada fecha **sem** o jogo; as perguntas gerais são corrigidas só com os jogos disputados.
  - As perguntas sobre aquele jogo ficam **pendentes**, com as respostas **travadas no prazo original**.
  - Quando o jogo é disputado, os pontos entram na **rodada mais próxima da data em que ele aconteceu**. Se o rascunho dessa rodada ainda não existia, o jogo também entra nas perguntas gerais dela (rodada com 11 jogos).
  - Cancelado de vez, ou sem data até o fim do campeonato: a pergunta é anulada.
  - Vale também para jogos **antecipados**. Na temporada real de 2026, 10 jogos foram remarcados para outras rodadas; ex.: Chapecoense × Vasco, da R21, disputado em 14/11, conta na R35.
- **Nomes de jogador:**
  - correspondência exata e única (nome, nome curto ou apelido) é aceita direto;
  - caso contrário, aparece "Você quis dizer…?" com até 5 opções, e a resposta salva é sempre o **ID** do jogador;
  - uma palavra só que aparece no nome de vários jogadores (ex.: "Pedro", "Gabriel") também pede confirmação.

---

## Testes

| Suíte | Comando | Cobertura |
|---|---|---|
| Backend (unidade + integração) | `cd backend && python -m pytest` | 207 testes. Correção de cada modelo, fuzzy matching, adapter com respostas reais, cache/retry, auth/LGPD, fluxo de aprovação, prazos, fechamento, adiados, ranking, correções manuais, simulação. Precisa de PostgreSQL e Redis locais (`DATABASE_URL` aponta para um banco de teste que é recriado). |
| Frontend (componentes) | `cd frontend && npm test` | Seletor de jogador ("Você quis dizer…?"), cartões de pergunta, cliente da API. |
| E2E (navegador) | `cd frontend && npx playwright test --trace off` | Admin publica a rodada; participante responde (inclusive "Arrascaetaa" → sugestões); cadastro; celular sem rolagem horizontal. |

Para preparar o E2E:
1. Prepare o banco:

   ```bash
   cd backend && DATABASE_URL=.../bolao_e2e PYTHONPATH=. python scripts/e2e_seed.py
   ```

2. Suba a API na porta 8080 com esse banco e o frontend na 3000.

---

## Manutenção e extensão

- **Novo modelo de pergunta:**
  1. Crie uma classe em `backend/app/domain/templates/catalog.py` (ou num arquivo novo importado ali), subclasse de `Template`, decorada com `@register`. Ela define `variants()` (gera os enunciados) e `solve()` (correção explícita).
  2. Escreva os testes de correção em `tests/unit/test_templates.py`. Um teste verifica que todo modelo registrado tem testes.
  3. Rode `manage seed` para criar a linha de pontos/ativação.
- **Formato do Flashscore mudou:**
  1. Só `integrations/flashscore/adapter.py` quebra, com `FlashscoreFormatError`, e os testes de contrato apontam o campo.
  2. Grave novas respostas em `fixtures/` e ajuste o adapter. O resto do sistema continua com os dados já gravados.
- **Atualizar o scraper:** mude `SCRAPER_REF` em `scraper/Dockerfile`, rode os testes e a simulação.
- **Nova temporada:**
  1. Ajuste `FLASHSCORE_TOURNAMENT_LINK` se necessário.
  2. Marque a temporada antiga como inativa.
  3. Rode `make seed` (o comando avisa sobre clubes que subiram ou caíram) e `make backfill`.

---

## Limitações conhecidas

- O flashscore-scraper é um projeto de terceiros, não oficial. Se o Flashscore mudar o site, o scraper pode parar. O sistema continua funcionando com os dados já gravados e avisa nos logs; o admin pode corrigir resultados manualmente.
- O campo `goals` de `/tournaments/top-scorers` veio inconsistente nos testes. Por isso a artilharia usada nas perguntas é calculada a partir dos eventos gravados (`make backfill`), e o endpoint é só um plano B.
- A correção manual de **placar** de um jogo não altera os **eventos** (autores de gol, cartões). Para perguntas sobre eventos, use **Corrigir gabarito**.
- Termos de Uso e Política de Privacidade são modelos iniciais.
