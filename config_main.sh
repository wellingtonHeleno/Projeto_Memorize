# =========================
# Projeto Memorize (Angular + FastAPI)
# =========================

# Frontend Angular -> /memorize/
register_project \
  "memorize" \
  "/home/wellington/Documentos/Projeto_Memorize/memorize" \
  "git pull && npm ci && npx ng build --configuration production && ([ -f dist/memorize/browser/index.html ] || cp dist/memorize/browser/index.csr.html dist/memorize/browser/index.html) && chmod -R o+rX dist/memorize/browser"

# Backend FastAPI -> /api_memorize/ (PM2 porta 8002)
register_project \
  "api_memorize" \
  "/home/wellington/Documentos/Projeto_Memorize/memorize_api" \
  "git pull && pm2 restart api-memorize || pm2 start ./venv/bin/uvicorn --name api-memorize --cwd /home/wellington/Documentos/Projeto_Memorize/memorize_api --interpreter none -- main:app --host 127.0.0.1 --port 8002 && pm2 save"