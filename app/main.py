import csv
import io
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

import chromadb
import duckdb
import httpx
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
from pydantic import BaseModel
from pypdf import PdfReader
from websockets.exceptions import ConnectionClosed

BASE_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = BASE_DIR / "docs"
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = Path(__file__).resolve().parent / "static"

DEFAULT_MODE = os.getenv("APP_MODE", "rag").strip().lower()
DEFAULT_MODEL = os.getenv("MODEL_FILE", "Llama-3.2-3B-Instruct-Q4_K_M.gguf")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://127.0.0.1:8080/v1")
TEMPERATURE = float(os.getenv("TEMPERATURE", "0.6"))
TOP_P = float(os.getenv("TOP_P", "0.9"))
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "512"))
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "2"))
KB_FILE = DOCS_DIR / "knowledge_base.txt"
CSV_FILE = DATA_DIR / "facturas.csv"
VALID_MODES = {"chat", "rag", "agentia"}
MODE_LABELS = {
    "chat": "Chat simple",
    "rag": "RAG",
    "agentia": "Agente SQL",
}
MODE_DESCRIPTIONS = {
    "chat": "Conversación general usando solo el modelo seleccionado.",
    "rag": "Busca contexto en la base de conocimiento y responde con ese apoyo.",
    "agentia": "Intenta traducir preguntas a SQL sobre el CSV cargado y explicarlo al usuario.",
}

app = FastAPI(title="RAG + llama.cpp suite v3")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

client = AsyncOpenAI(base_url=LLM_BASE_URL, api_key="not-needed")
chroma_client = chromadb.Client()
collection = chroma_client.get_or_create_collection("knowledge-base")


class KnowledgeBasePayload(BaseModel):
    text: str


def read_text_file(path: Path, fallback: str) -> str:
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return fallback


SYSTEM_PROMPTS = {
    "chat": read_text_file(DOCS_DIR / "system_prompt_chat.txt", "Eres un asistente útil y claro."),
    "rag": read_text_file(DOCS_DIR / "system_prompt_rag.txt", "Usa solo el contexto proporcionado."),
    "agentia": read_text_file(DOCS_DIR / "system_prompt_agentia.txt", "Genera SQL válido o responde No."),
}


def normalize_mode(mode: str | None) -> str:
    mode = (mode or DEFAULT_MODE).strip().lower()
    return mode if mode in VALID_MODES else DEFAULT_MODE


async def fetch_available_models() -> List[Dict[str, str]]:
    url = f"{LLM_BASE_URL.rstrip('/')}/models"
    try:
        async with httpx.AsyncClient(timeout=10.0) as http:
            response = await http.get(url)
            response.raise_for_status()
            payload = response.json()
    except Exception:
        return [{"id": DEFAULT_MODEL, "label": DEFAULT_MODEL}]

    raw_models = payload.get("data") or payload.get("models") or []
    models: List[Dict[str, str]] = []
    for item in raw_models:
        if isinstance(item, str):
            model_id = item
        else:
            model_id = item.get("id") or item.get("model") or item.get("name")
        if model_id:
            models.append({"id": model_id, "label": model_id})
    if not models:
        models.append({"id": DEFAULT_MODEL, "label": DEFAULT_MODEL})
    return models


def parse_kb_text(text: str) -> List[str]:
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return []
    chunks = [chunk.strip() for chunk in re.split(r"\n\s*\n", text) if chunk.strip()]
    return chunks


def load_knowledge_base_text() -> str:
    if not KB_FILE.exists():
        return ""
    return KB_FILE.read_text(encoding="utf-8").strip()


def load_knowledge_base_docs() -> List[str]:
    return parse_kb_text(load_knowledge_base_text())


def save_knowledge_base_text(text: str) -> None:
    KB_FILE.write_text(text.strip() + "\n" if text.strip() else "", encoding="utf-8")
    refresh_collection()


def refresh_collection() -> None:
    docs = load_knowledge_base_docs()
    existing = collection.get()
    ids = existing.get("ids", []) if existing else []
    if ids:
        collection.delete(ids=ids)
    if docs:
        collection.add(documents=docs, ids=[f"doc_{i}" for i in range(len(docs))])


def ensure_seed_files() -> None:
    if not KB_FILE.exists():
        KB_FILE.write_text(
            "\n\n".join([
                "Lostsys desarrolla aplicaciones corporativas, CRMs, ERPs y portales internos.",
                "Lostsys ofrece formación técnica en IA, Data, desarrollo y DevOps.",
                "Lostsys ayuda a implantar procesos de CI/CD y automatización con enfoque DevOps.",
            ]) + "\n",
            encoding="utf-8",
        )
    if not CSV_FILE.exists():
        CSV_FILE.write_text(
            "fecha,cliente,pais,importe\n2026-01-15,Acme,España,1200\n2026-01-20,Globex,Francia,980\n2026-02-03,Initech,España,1430\n",
            encoding="utf-8",
        )


ensure_seed_files()
refresh_collection()


def parse_payload(data: Any) -> Tuple[str, str, List[dict]]:
    if isinstance(data, list):
        return DEFAULT_MODE, DEFAULT_MODEL, data
    if isinstance(data, dict):
        mode = normalize_mode(data.get("mode"))
        model = str(data.get("model") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        messages = data.get("messages", [])
        if not isinstance(messages, list):
            messages = []
        return mode, model, messages
    return DEFAULT_MODE, DEFAULT_MODEL, []


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return RedirectResponse("/static/index.html")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "default_mode": DEFAULT_MODE,
        "default_model": DEFAULT_MODEL,
        "llm_base_url": LLM_BASE_URL,
        "knowledge_documents": len(load_knowledge_base_docs()),
        "csv_file": CSV_FILE.name,
    }


@app.get("/models")
async def models():
    return {"models": await fetch_available_models(), "default_model": DEFAULT_MODEL}


@app.get("/knowledge-base")
async def get_knowledge_base():
    text = load_knowledge_base_text()
    docs = load_knowledge_base_docs()
    return {"text": text, "documents": docs, "count": len(docs)}


@app.put("/knowledge-base")
async def update_knowledge_base(payload: KnowledgeBasePayload):
    save_knowledge_base_text(payload.text)
    docs = load_knowledge_base_docs()
    return {"ok": True, "count": len(docs), "documents": docs}


@app.post("/upload/documents")
async def upload_documents(files: List[UploadFile] = File(...), mode: str = Form("append")):
    mode = mode.lower().strip()
    if mode not in {"append", "replace"}:
        raise HTTPException(status_code=400, detail="mode debe ser append o replace")

    extracted: List[str] = []
    for file in files:
        filename = file.filename or "documento"
        suffix = Path(filename).suffix.lower()
        content = await file.read()
        if not content:
            continue
        if suffix in {".txt", ".md"}:
            text = content.decode("utf-8", errors="ignore").strip()
            if text:
                extracted.extend(parse_kb_text(text))
        elif suffix == ".pdf":
            reader = PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages]
            text = "\n\n".join(page.strip() for page in pages if page.strip())
            if text:
                extracted.extend(parse_kb_text(text))
        elif suffix == ".csv":
            text = content.decode("utf-8", errors="ignore").strip()
            if text:
                extracted.extend(parse_kb_text(text))
        else:
            raise HTTPException(status_code=400, detail=f"Formato no soportado: {suffix}")

    current_docs = [] if mode == "replace" else load_knowledge_base_docs()
    merged_docs = current_docs + extracted
    save_knowledge_base_text("\n\n".join(merged_docs))
    return {"ok": True, "added": len(extracted), "count": len(merged_docs)}


@app.post("/upload/csv")
async def upload_csv(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Debes subir un archivo CSV")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo CSV está vacío")
    CSV_FILE.write_bytes(content)
    return {"ok": True, "filename": file.filename, "columns": dataset_columns()}


@app.get("/dataset-info")
async def dataset_info():
    return {"filename": CSV_FILE.name, "columns": dataset_columns(), "preview": dataset_preview()}


@app.get("/config")
async def config():
    return {
        "default_mode": DEFAULT_MODE,
        "default_model": DEFAULT_MODEL,
        "available_modes": [
            {"id": mode, "label": MODE_LABELS[mode], "description": MODE_DESCRIPTIONS[mode]}
            for mode in ["chat", "rag", "agentia"]
        ],
        "models": await fetch_available_models(),
        "knowledge_count": len(load_knowledge_base_docs()),
        "dataset_columns": dataset_columns(),
        "dataset_file": CSV_FILE.name,
    }


@app.websocket("/init")
async def init(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            mode, model, messages = parse_payload(data)
            await websocket.send_json({"action": "init_system_response", "mode": mode})
            await process_messages(mode, model, messages, websocket)
            await websocket.send_json({"action": "finish_system_response", "mode": mode})
    except (WebSocketDisconnect, ConnectionClosed):
        print("Conexión cerrada")


async def process_messages(mode: str, model: str, messages: List[dict], websocket: WebSocket):
    if not messages:
        await websocket.send_json({"action": "append_system_response", "content": "No se recibió ningún mensaje."})
        return
    if mode == "chat":
        await run_chat(model, messages, websocket)
    elif mode == "rag":
        await run_rag(model, messages, websocket)
    elif mode == "agentia":
        await run_agentia(model, messages, websocket)
    else:
        await websocket.send_json({"action": "append_system_response", "content": f"Modo no válido: {mode}"})


async def stream_completion(model: str, messages: List[dict], websocket: WebSocket, *, temperature: float | None = None, max_tokens: int | None = None):
    response = await client.chat.completions.create(
        model=model,
        messages=messages,
        top_p=TOP_P,
        temperature=temperature if temperature is not None else TEMPERATURE,
        max_tokens=max_tokens if max_tokens is not None else MAX_TOKENS,
        stream=True,
    )
    async for chunk in response:
        if not chunk.choices or not chunk.choices[0].delta or not chunk.choices[0].delta.content:
            continue
        await websocket.send_json({"action": "append_system_response", "content": chunk.choices[0].delta.content})


async def run_chat(model: str, messages: List[dict], websocket: WebSocket):
    payload = [{"role": "system", "content": SYSTEM_PROMPTS["chat"]}] + messages
    await stream_completion(model, payload, websocket)


async def run_rag(model: str, messages: List[dict], websocket: WebSocket):
    question = messages[-1]["content"]
    docs = load_knowledge_base_docs()
    if not docs:
        await websocket.send_json({"action": "append_system_response", "content": "La base de conocimiento está vacía. Añade contenido desde el panel lateral."})
        return
    results = collection.query(query_texts=[question], n_results=min(RAG_TOP_K, len(docs)))
    retrieved = results["documents"][0] if results and results.get("documents") else []
    context = "\n\n".join(f"- {item}" for item in retrieved)
    payload = [{
        "role": "system",
        "content": SYSTEM_PROMPTS["rag"] + "\n\nContexto recuperado:\n" + context,
    }] + messages
    await stream_completion(model, payload, websocket)


def dataset_columns() -> List[str]:
    if not CSV_FILE.exists():
        return []
    try:
        with CSV_FILE.open("r", encoding="utf-8", newline="") as f:
            reader = csv.reader(f)
            return next(reader, [])
    except Exception:
        return []


def dataset_preview(limit: int = 5) -> List[Dict[str, Any]]:
    if not CSV_FILE.exists():
        return []
    try:
        query = f"SELECT * FROM read_csv_auto('{CSV_FILE.as_posix()}') LIMIT {limit}"
        relation = duckdb.sql(query)
        columns = [desc[0] for desc in relation.description]
        return [dict(zip(columns, row)) for row in relation.fetchall()]
    except Exception:
        return []


def build_agentia_prompt() -> str:
    columns = dataset_columns()
    preview = dataset_preview(3)
    schema = ", ".join(columns) if columns else "sin columnas detectadas"
    return (
        SYSTEM_PROMPTS["agentia"]
        + "\n\nLa tabla lógica se llama facturas."
        + f"\nColumnas disponibles: {schema}."
        + f"\nEjemplos de filas: {json.dumps(preview, ensure_ascii=False)}"
        + "\nResponde solo con una consulta SQL SELECT válida sobre la tabla facturas, o con 'No' si no procede."
    )


def clean_sql(sql: str) -> str:
    sql = (sql or "").strip()
    for marker in ["<|end_of_text|>", "</think>"]:
        if marker in sql:
            sql = sql.split(marker, 1)[-1].strip()
    sql = re.sub(r"^```sql", "", sql, flags=re.IGNORECASE).strip()
    sql = re.sub(r"^```", "", sql).strip()
    sql = re.sub(r"```$", "", sql).strip()
    return sql


def execute_query(sql: str) -> List[Dict[str, Any]]:
    safe_sql = sql.replace("FROM facturas", f"FROM read_csv_auto('{CSV_FILE.as_posix()}')")
    relation = duckdb.sql(safe_sql)
    columns = [desc[0] for desc in relation.description]
    rows = relation.fetchall()
    return [dict(zip(columns, row)) for row in rows]


async def run_agentia(model: str, messages: List[dict], websocket: WebSocket):
    if not CSV_FILE.exists():
        await websocket.send_json({"action": "append_system_response", "content": "No hay CSV cargado. Sube uno desde el panel lateral."})
        return

    user_message = messages[-1]["content"]
    planner_messages = [
        {"role": "system", "content": build_agentia_prompt()},
        {"role": "user", "content": user_message},
    ]
    plan_response = await client.chat.completions.create(
        model=model,
        messages=planner_messages,
        top_p=TOP_P,
        temperature=0.2,
        max_tokens=200,
        stream=False,
    )
    sql = clean_sql(plan_response.choices[0].message.content or "No")

    if not sql or sql.lower().startswith("no"):
        fallback = [{"role": "system", "content": SYSTEM_PROMPTS["chat"]}] + messages
        await stream_completion(model, fallback, websocket)
        return

    try:
        rows = execute_query(sql)
    except Exception as exc:
        await websocket.send_json({"action": "append_system_response", "content": f"SQL generado:\n{sql}\n\nNo se pudo ejecutar la consulta: {exc}"})
        return

    await websocket.send_json({"action": "append_system_response", "content": f"SQL generado:\n{sql}\n\n"})

    explanation_messages = [
        {
            "role": "system",
            "content": "Responde de forma breve en español usando solo el resultado SQL proporcionado. Si el resultado está vacío, dilo claramente.",
        },
        {
            "role": "user",
            "content": f"Pregunta original: {user_message}\n\nResultado SQL: {json.dumps(rows, ensure_ascii=False)}",
        },
    ]
    await stream_completion(model, explanation_messages, websocket, temperature=0.3, max_tokens=250)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
