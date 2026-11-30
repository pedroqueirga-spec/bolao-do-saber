# Atalhos de operação (rodam dentro dos containers do docker compose)
DC = docker compose
MANAGE = $(DC) exec app python -m app.cli.manage

.PHONY: up up-dev down logs seed admin backfill squads simulate test test-backend test-frontend e2e

up:            ## sobe tudo (produção)
	$(DC) up -d --build

up-dev:        ## sobe tudo + Mailpit (caixa de e-mail de teste em http://localhost:8025)
	$(DC) --profile dev up -d --build

down:
	$(DC) down

logs:
	$(DC) logs -f --tail=100 app worker scheduler

seed:          ## clubes, temporada, modelos de pergunta e elencos
	$(MANAGE) seed
	$(MANAGE) import-teams
	$(MANAGE) import-squads

backfill:      ## calendário + eventos de todos os jogos já disputados
	$(MANAGE) sync --backfill

admin:         ## make admin EMAIL=voce@exemplo.com.br
	$(MANAGE) create-admin --email $(EMAIL) --name Admin

squads:
	$(MANAGE) import-squads --force

simulate:      ## make simulate ROUND=37 [POSTPONE=auto] [USERS=20]
	$(MANAGE) simulate --round $(ROUND) --users $(or $(USERS),20) $(if $(POSTPONE),--postpone $(POSTPONE),)

test: test-backend test-frontend

test-backend:
	cd backend && python -m pytest

test-frontend:
	cd frontend && npm test

e2e:
	cd frontend && npx playwright test --trace off
