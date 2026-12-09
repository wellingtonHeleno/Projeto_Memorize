#!/bin/bash
set -e

NOME_PM2="api-memorize"
DIR_PROJETO="/home/wellington/Documentos/Projeto_Memorize"
DIR_FRONT="$DIR_PROJETO/memorize"
DIR_BACK="$DIR_PROJETO/memorize_api"
DIR_DIST="$DIR_FRONT/dist/memorize/browser"

APP_MODULE="main:app"
HOST_BIND="127.0.0.1"
PORTA_BIND="8002"

case "$1" in
  pull)
    echo "=== Atualizando repositório do Projeto Memorize ==="
    cd "$DIR_PROJETO"
    git pull origin main
    ;;

  build)
    echo "=== Buildando Frontend Angular (memorize) ==="
    cd "$DIR_FRONT"
    if [ -f "package-lock.json" ]; then
      npm ci
    else
      npm install
    fi
    rm -rf .angular/prerender-root dist
    npx ng build --configuration production

    if [ ! -f "$DIR_DIST/index.html" ] && [ -f "$DIR_DIST/index.csr.html" ]; then
      cp "$DIR_DIST/index.csr.html" "$DIR_DIST/index.html"
    fi

    echo "=== Ajustando permissões para o Nginx ==="
    chmod o+x /home/wellington /home/wellington/Documentos "$DIR_PROJETO" "$DIR_FRONT"
    chmod -R o+rX "$DIR_DIST"

    echo "=== Preparando Backend FastAPI ($NOME_PM2) ==="
    cd "$DIR_BACK"
    if [ ! -d "venv" ]; then
      python3 -m venv venv
    fi
    ./venv/bin/pip install -q fastapi uvicorn python-multipart

    echo "=== Reiniciando serviço no PM2 ($NOME_PM2) ==="
    if pm2 describe "$NOME_PM2" > /dev/null 2>&1; then
      pm2 restart "$NOME_PM2"
    else
      pm2 start ./venv/bin/uvicorn \
        --name "$NOME_PM2" \
        --cwd "$DIR_BACK" \
        --interpreter none \
        -- "$APP_MODULE" --host "$HOST_BIND" --port "$PORTA_BIND"
      pm2 save
    fi

    echo "=== Projeto Memorize (front + back) atualizado com sucesso! ==="
    ;;

  *)
    echo "Uso: $0 {pull|build}"
    exit 1
    ;;
esac