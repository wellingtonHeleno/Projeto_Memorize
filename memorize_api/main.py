import difflib
import hashlib
import hmac
import json
import os
import random
import secrets
import sqlite3
import unicodedata
from contextlib import contextmanager
from typing import List, Optional

from fastapi import APIRouter, Cookie, Depends, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DIRETORIO_BASE = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_DB = os.path.join(DIRETORIO_BASE, "flashcards.db")
ARQUIVOS_EXTERNOS_PADRAO = [
    os.path.join(DIRETORIO_BASE, "palavras.json"),
    os.path.join(DIRETORIO_BASE, "palavras_1000_ingles.json"),
]

# Intervalo (em turnos) conforme a pontuação verde (1 a 9)
INTERVALOS_VERDES = [6, 8, 11, 15, 21, 29, 40, 54, 70]


# =========================
# Utilitários de Texto e Senha
# =========================

def normalizar(texto: str) -> str:
    """Remove acentos, espaços extras e converte para minúsculas."""
    texto = texto.strip().lower()
    nfkd = unicodedata.normalize("NFD", texto)
    return "".join(c for c in nfkd if unicodedata.category(c) != "Mn")


def verificar_traducao(resposta_usuario: str, traducoes_validas: list[str]) -> tuple[bool, bool, str]:
    resp = normalizar(resposta_usuario)
    if not resp:
        return False, False, traducoes_validas[0]

    melhor_ratio = 0.0
    melhor_alvo = traducoes_validas[0]

    for alvo_original in traducoes_validas:
        alvo = normalizar(alvo_original)
        if resp == alvo:
            return True, True, alvo_original

        ratio = difflib.SequenceMatcher(None, resp, alvo).ratio()
        if ratio > melhor_ratio:
            melhor_ratio = ratio
            melhor_alvo = alvo_original

    tamanho = len(normalizar(melhor_alvo))
    if tamanho <= 3:
        limiar = 1.0
    elif tamanho <= 5:
        limiar = 0.75
    else:
        limiar = 0.80

    return (melhor_ratio >= limiar), False, melhor_alvo


def gerar_hash_senha(senha: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verificar_senha(senha: str, hash_salvo: str) -> bool:
    try:
        salt, hex_dk = hash_salvo.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), hex_dk)


def calcular_intervalo(verdes: int, amarelos: int) -> int:
    if amarelos >= 3:
        return 2
    if amarelos == 2:
        return 3
    if amarelos == 1:
        return 4
    if verdes == 0:
        return 5
    idx = min(verdes, len(INTERVALOS_VERDES)) - 1
    return INTERVALOS_VERDES[idx]


def normalizar_dados_json(dados) -> list[dict]:
    if isinstance(dados, list):
        itens_brutos = dados
    elif isinstance(dados, dict):
        if "palavras" in dados and isinstance(dados["palavras"], list):
            itens_brutos = dados["palavras"]
        else:
            itens_brutos = [{"en": k, "pt": v} for k, v in dados.items()]
    else:
        raise ValueError("Formato de JSON inválido.")

    normalizados = []
    for item in itens_brutos:
        if not isinstance(item, dict) or "en" not in item or "pt" not in item:
            continue
        en = str(item["en"]).strip()
        pt_bruto = item["pt"]
        if isinstance(pt_bruto, str):
            pt = [t.strip() for t in pt_bruto.split(",") if t.strip()]
        elif isinstance(pt_bruto, list):
            pt = [str(t).strip() for t in pt_bruto if str(t).strip()]
        else:
            continue

        if en and pt:
            normalizados.append(
                {
                    "en": en,
                    "pt": pt,
                    "verdes": int(item.get("verdes", 0)),
                    "amarelos": int(item.get("amarelos", 0)),
                    "proximo_turno": int(item.get("proximo_turno", 0)),
                }
            )
    return normalizados


# =========================
# Camada SQLite
# =========================

@contextmanager
def get_db():
    conn = sqlite3.connect(ARQUIVO_DB, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def inicializar_db():
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                turno INTEGER NOT NULL DEFAULT 1,
                ultima_palavra TEXT
            );

            CREATE TABLE IF NOT EXISTS sessoes (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS palavras (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                en TEXT NOT NULL,
                en_lower TEXT NOT NULL,
                pt_json TEXT NOT NULL,
                verdes INTEGER NOT NULL DEFAULT 0,
                amarelos INTEGER NOT NULL DEFAULT 0,
                proximo_turno INTEGER NOT NULL DEFAULT 0,
                UNIQUE(user_id, en_lower),
                FOREIGN KEY (user_id) REFERENCES usuarios(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_palavras_user_verdes
                ON palavras(user_id, verdes);
            """
        )


def importar_dados_para_usuario(conn: sqlite3.Connection, user_id: int, dados) -> tuple[int, int]:
    novas = normalizar_dados_json(dados)
    adicionadas = 0
    ignoradas = 0

    for item in novas:
        en_lower = item["en"].lower()
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO palavras (user_id, en, en_lower, pt_json, verdes, amarelos, proximo_turno)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                item["en"],
                en_lower,
                json.dumps(item["pt"], ensure_ascii=False),
                item["verdes"],
                item["amarelos"],
                item["proximo_turno"],
            ),
        )
        if cur.rowcount > 0:
            adicionadas += 1
        else:
            ignoradas += 1

    return adicionadas, ignoradas


def popular_palavras_padrao(conn: sqlite3.Connection, user_id: int):
    for caminho in ARQUIVOS_EXTERNOS_PADRAO:
        if os.path.exists(caminho):
            with open(caminho, "r", encoding="utf-8") as f:
                importar_dados_para_usuario(conn, user_id, json.load(f))
            break


def obter_status_usuario(conn: sqlite3.Connection, user_id: int) -> dict:
    user = conn.execute("SELECT username, turno FROM usuarios WHERE id = ?", (user_id,)).fetchone()
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(CASE WHEN verdes >= 10 THEN 1 ELSE 0 END), 0) AS aprendidas
        FROM palavras
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    total = row["total"]
    aprendidas = row["aprendidas"]
    return {
        "username": user["username"],
        "total": total,
        "aprendidas": aprendidas,
        "turno": user["turno"],
        "todas_aprendidas": total > 0 and aprendidas == total,
    }


def escolher_proxima_palavra(conn: sqlite3.Connection, user_id: int) -> Optional[dict]:
    user = conn.execute(
        "SELECT turno, ultima_palavra FROM usuarios WHERE id = ?", (user_id,)
    ).fetchone()
    turno = user["turno"]
    ultima = user["ultima_palavra"]

    ativas = conn.execute(
        "SELECT * FROM palavras WHERE user_id = ? AND verdes < 10", (user_id,)
    ).fetchall()

    pool = ativas if ativas else conn.execute(
        "SELECT * FROM palavras WHERE user_id = ?", (user_id,)
    ).fetchall()

    if not pool:
        return None

    candidatas = [p for p in pool if p["en"] != ultima]
    if not candidatas:
        candidatas = pool

    def chave_prioridade(p):
        vencida = p["proximo_turno"] <= turno
        desempate = random.random()
        if vencida:
            return (0, -p["amarelos"], p["verdes"], p["proximo_turno"], desempate)
        return (1, p["proximo_turno"], -p["amarelos"], p["verdes"], desempate)

    escolhida = min(candidatas, key=chave_prioridade)
    conn.execute("UPDATE usuarios SET ultima_palavra = ? WHERE id = ?", (escolhida["en"], user_id))
    return dict(escolhida)


# =========================
# FastAPI & Autenticação
# =========================

inicializar_db()
app = FastAPI(title="Memorização de Inglês API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://weflocal.local",
        "http://localhost:4200",
        "http://127.0.0.1:4200",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

router = APIRouter(prefix="/flashcards-api")


class AuthPayload(BaseModel):
    username: str
    password: str


class RespostaPayload(BaseModel):
    en: str
    resposta: str


class NovaPalavraPayload(BaseModel):
    en: str
    pt: List[str]


def get_usuario_atual(session_token: Optional[str] = Cookie(default=None)) -> dict:
    if not session_token:
        raise HTTPException(status_code=401, detail="Não autenticado.")
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.turno
            FROM sessoes s
            JOIN usuarios u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (session_token,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
        return dict(row)


@router.post("/register")
def api_register(payload: AuthPayload, response: Response):
    username = payload.username.strip().lower()
    if len(username) < 2 or len(payload.password) < 4:
        raise HTTPException(
            status_code=400,
            detail="Usuário precisa ter pelo menos 2 caracteres e senha pelo menos 4.",
        )

    with get_db() as conn:
        existente = conn.execute(
            "SELECT id FROM usuarios WHERE username = ?", (username,)
        ).fetchone()
        if existente:
            raise HTTPException(status_code=409, detail="Esse nome de usuário já existe.")

        cur = conn.execute(
            "INSERT INTO usuarios (username, password_hash) VALUES (?, ?)",
            (username, gerar_hash_senha(payload.password)),
        )
        user_id = cur.lastrowid
        popular_palavras_padrao(conn, user_id)

        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO sessoes (token, user_id) VALUES (?, ?)", (token, user_id))
        status = obter_status_usuario(conn, user_id)

    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        samesite="lax",
        path="/flashcards-api",
        max_age=60 * 60 * 24 * 30,
    )
    return {"ok": True, "status": status}


@router.post("/login")
def api_login(payload: AuthPayload, response: Response):
    username = payload.username.strip().lower()
    with get_db() as conn:
        user = conn.execute(
            "SELECT id, password_hash FROM usuarios WHERE username = ?", (username,)
        ).fetchone()
        if not user or not verificar_senha(payload.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")

        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO sessoes (token, user_id) VALUES (?, ?)", (token, user["id"]))
        status = obter_status_usuario(conn, user["id"])

    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        samesite="lax",
        path="/flashcards-api",
        max_age=60 * 60 * 24 * 30,
    )
    return {"ok": True, "status": status}


@router.post("/logout")
def api_logout(response: Response, session_token: Optional[str] = Cookie(default=None)):
    if session_token:
        with get_db() as conn:
            conn.execute("DELETE FROM sessoes WHERE token = ?", (session_token,))
    response.delete_cookie("session_token", path="/flashcards-api")
    return {"ok": True}


@router.get("/me")
def api_me(user: dict = Depends(get_usuario_atual)):
    with get_db() as conn:
        return {"status": obter_status_usuario(conn, user["id"])}


@router.get("/proximo")
def api_proximo(user: dict = Depends(get_usuario_atual)):
    with get_db() as conn:
        card = escolher_proxima_palavra(conn, user["id"])
        status = obter_status_usuario(conn, user["id"])
        return {
            "status": status,
            "card": (
                {
                    "en": card["en"],
                    "verdes": card["verdes"],
                    "amarelos": card["amarelos"],
                }
                if card
                else None
            ),
        }


@router.post("/responder")
def api_responder(payload: RespostaPayload, user: dict = Depends(get_usuario_atual)):
    with get_db() as conn:
        palavra = conn.execute(
            "SELECT * FROM palavras WHERE user_id = ? AND en_lower = ?",
            (user["id"], payload.en.strip().lower()),
        ).fetchone()
        if not palavra:
            raise HTTPException(status_code=404, detail="Palavra não encontrada.")

        traducoes = json.loads(palavra["pt_json"])
        acertou, exato, alvo = verificar_traducao(payload.resposta, traducoes)

        verdes = palavra["verdes"]
        amarelos = palavra["amarelos"]
        if acertou:
            if amarelos > 0:
                amarelos -= 1
            else:
                verdes = min(10, verdes + 1)
        else:
            if verdes > 0:
                verdes -= 1
            else:
                amarelos += 1

        turno_atual = conn.execute(
            "SELECT turno FROM usuarios WHERE id = ?", (user["id"],)
        ).fetchone()["turno"]
        proximo_turno = turno_atual + calcular_intervalo(verdes, amarelos)

        conn.execute(
            """
            UPDATE palavras
            SET verdes = ?, amarelos = ?, proximo_turno = ?
            WHERE id = ?
            """,
            (verdes, amarelos, proximo_turno, palavra["id"]),
        )
        conn.execute("UPDATE usuarios SET turno = turno + 1 WHERE id = ?", (user["id"],))
        status = obter_status_usuario(conn, user["id"])

        return {
            "acertou": acertou,
            "exato": exato,
            "alvo": alvo,
            "traducoes": traducoes,
            "verdes": verdes,
            "amarelos": amarelos,
            "status": status,
        }


@router.post("/palavras")
def api_adicionar_palavra(payload: NovaPalavraPayload, user: dict = Depends(get_usuario_atual)):
    en_limpo = payload.en.strip()
    trads_limpas = [t.strip() for t in payload.pt if t.strip()]
    if not en_limpo or not trads_limpas:
        raise HTTPException(status_code=400, detail="Palavra e traduções são obrigatórias.")

    with get_db() as conn:
        en_lower = en_limpo.lower()
        existente = conn.execute(
            "SELECT id, pt_json FROM palavras WHERE user_id = ? AND en_lower = ?",
            (user["id"], en_lower),
        ).fetchone()

        if existente:
            atual = json.loads(existente["pt_json"])
            combinado = list(dict.fromkeys(atual + trads_limpas))
            conn.execute(
                "UPDATE palavras SET pt_json = ? WHERE id = ?",
                (json.dumps(combinado, ensure_ascii=False), existente["id"]),
            )
        else:
            turno_atual = conn.execute(
                "SELECT turno FROM usuarios WHERE id = ?", (user["id"],)
            ).fetchone()["turno"]
            conn.execute(
                """
                INSERT INTO palavras (user_id, en, en_lower, pt_json, verdes, amarelos, proximo_turno)
                VALUES (?, ?, ?, ?, 0, 0, ?)
                """,
                (user["id"], en_limpo, en_lower, json.dumps(trads_limpas, ensure_ascii=False), turno_atual),
            )
        status = obter_status_usuario(conn, user["id"])

    return {"ok": True, "status": status}


@router.post("/importar")
async def api_importar_json(arquivo: UploadFile = File(...), user: dict = Depends(get_usuario_atual)):
    conteudo = await arquivo.read()
    try:
        dados = json.loads(conteudo.decode("utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"JSON inválido: {e}")

    with get_db() as conn:
        try:
            adicionadas, ignoradas = importar_dados_para_usuario(conn, user["id"], dados)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        status = obter_status_usuario(conn, user["id"])

    return {"adicionadas": adicionadas, "ignoradas": ignoradas, "status": status}


app.include_router(router)