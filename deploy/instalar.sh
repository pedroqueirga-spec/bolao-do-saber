#!/usr/bin/env bash
# Instala o Bolão do Saber num servidor Ubuntu 22.04/24.04 novo (teste fechado).
#
# Uso (como root, no servidor):
#   curl -fsSL https://raw.githubusercontent.com/USUARIO/REPOSITORIO/main/deploy/instalar.sh | bash -s USUARIO/REPOSITORIO
#
# Sem GitHub (código enviado num .zip e descompactado em /opt/bolao):
#   bash /opt/bolao/deploy/instalar.sh local
#
# Pode ser rodado de novo sem problema: atualiza o código e mantém o .env e os dados.
set -euo pipefail

REPO="${1:?Informe o repositório do GitHub (ex.: fulano/bolao-do-saber) ou 'local'}"
DIR=/opt/bolao
say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
ask() { local v; read -r -p "$1" v </dev/tty; printf '%s' "$v"; }
ask_secret() { local v; read -r -s -p "$1" v </dev/tty; echo >&2; printf '%s' "$v"; }

[ "$(id -u)" -eq 0 ] || { echo "Rode como root (ou com sudo)."; exit 1; }

say "1/7 Instalando programas básicos"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git curl openssl ca-certificates unzip >/dev/null

if ! command -v docker >/dev/null 2>&1; then
  say "2/7 Instalando o Docker"
  curl -fsSL https://get.docker.com | sh >/dev/null
else
  say "2/7 Docker já instalado"
fi

# memória extra para o primeiro build em servidores pequenos
if [ "$(free -m | awk '/Mem:/ {print $2}')" -lt 3500 ] && ! swapon --show | grep -q swapfile; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

if [ "$REPO" = "local" ]; then
  say "3/7 Usando o código já copiado em $DIR"
  [ -f "$DIR/docker-compose.yml" ] || { echo "Não achei $DIR/docker-compose.yml. Descompacte o .zip em $DIR."; exit 1; }
elif [ -d "$DIR/.git" ]; then
  say "3/7 Atualizando o código de github.com/$REPO"
  git -C "$DIR" pull --ff-only
else
  git clone "https://github.com/$REPO.git" "$DIR"
fi
cd "$DIR"

if [ ! -f .env ]; then
  say "4/7 Configuração (as senhas não aparecem enquanto você digita)"
  IP=$(curl -fsS https://api.ipify.org)
  SITE="${IP//./-}.sslip.io"
  ADMIN_EMAIL=$(ask "Seu e-mail (login de administrador): ")
  ADMIN_PASS=$(ask_secret "Senha do administrador (mínimo 8 caracteres): ")
  GMAIL=$(ask "Gmail que vai ENVIAR os e-mails do bolão: ")
  GMAIL_PASS=$(ask_secret "Senha de app do Gmail (16 letras): " | tr -d ' ')
  cat > .env <<EOF
APP_NAME="Bolão do Saber — Quiz do Brasileirão"
APP_ENV=staging
SITE_ADDRESS=$SITE
PUBLIC_BASE_URL=https://$SITE
API_BASE_URL=https://$SITE
SECRET_KEY=$(openssl rand -hex 32)
ADMIN_EMAIL=$ADMIN_EMAIL
POSTGRES_USER=bolao
POSTGRES_PASSWORD=$(openssl rand -hex 16)
POSTGRES_DB=bolao
FLASHSCORE_TOURNAMENT_LINK=/football/brazil/serie-a/
EMAIL_PROVIDER=smtp
EMAIL_FROM="Bolão do Saber <$GMAIL>"
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_TLS=true
SMTP_USER=$GMAIL
SMTP_PASSWORD=$GMAIL_PASS
EMAIL_RATE_PER_SECOND=2
# teste fechado: CAPTCHA desligado e limites folgados (muita gente na mesma rede)
SIGNUP_RATE_LIMIT=30/minute
LOGIN_RATE_LIMIT=60/minute
EOF
  chmod 600 .env
  NEW_ADMIN=1
else
  say "4/7 .env já existe: mantendo a configuração"
  SITE=$(grep '^SITE_ADDRESS=' .env | cut -d= -f2)
  NEW_ADMIN=0
fi

say "5/7 Construindo e subindo os serviços (a 1ª vez leva de 5 a 15 minutos)"
docker compose --profile publico up -d --build

echo -n "Aguardando a API ficar pronta"
for _ in $(seq 1 90); do
  if docker compose exec -T app python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/health')" >/dev/null 2>&1; then
    echo " ok"; break
  fi
  echo -n "."; sleep 5
done

M="docker compose exec -T app python -m app.cli.manage"
say "6/7 Carregando clubes, elencos, calendário e jogos do Brasileirão (alguns minutos)"
$M seed
$M import-teams
$M import-squads
$M sync --backfill
if [ "$NEW_ADMIN" = 1 ]; then
  $M create-admin --email "$ADMIN_EMAIL" --name "Administrador" --password "$ADMIN_PASS"
fi

say "7/7 Gerando o rascunho da próxima rodada (se estiver a menos de 5 dias)"
docker compose exec -T app python -c "
from app.db.session import session_scope
from app.services.lifecycle import run_lifecycle
with session_scope() as db:
    print(run_lifecycle(db))
"

say "Pronto! Abra no navegador: https://$SITE"
echo "   Painel do administrador: https://$SITE/admin"
echo "   O certificado HTTPS pode levar 1 a 2 minutos na primeira vez."
echo "   Você deve receber o e-mail 'Rascunho da Rodada ... pronto para revisão' no seu e-mail."
echo "   Ver logs:   cd $DIR && docker compose logs -f --tail=100 app worker"
