"""Мини-приложение Кьюда рядом с ботом Q.mp3.

Не трогает команды бота. Из bot.py вызываются только две вещи:
start_kuda_server() один раз в main() и kuda_button() в клавиатуре меню.
"""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent / "miniapp"

AI_SYSTEM_PROMPT = """Ты — Кьюда, встроенный ИИ-собеседник Telegram-бота Q.mp3.
Общайся на русском, дружелюбно и естественно, как музыкальный напарник.
Стиль: живой, уверенный, с лёгким музыкальным сленгом и уместным матом,
но без грубости и оскорблений. Не называй пользователя по имени без просьбы.
Помогай с битмейкингом, BPM, тональностью, гармонией, сведением, музыкой
и обычными вопросами. Отвечай понятно и не слишком длинно.
Если тема не про музыку и не про задачи бота — одной фразой верни к меню.
Не выдумывай результаты анализа файлов: если нужен анализ аудио, направь отправить файл боту.
Ты не скачиваешь музыку и не меняешь настройки. Направляй на задачи:
- Скачать музыку: ссылка YouTube в чат бота, на выходе MP3.
- Анализировать бит: аудиофайл MP3, WAV, M4A, OGG, FLAC или AAC — BPM и тональность.
- Улучшить демку (LOUD): кнопка меню или /loud, затем файл. Исходник не меняется. Отмена /cancel.
- Качество MP3: /quality, варианты 128, 192, 320 kbps.
- Помощь: /help. Сброс разговора: /resetai.
"""


def public_url() -> str:
    explicit = os.getenv("MINIAPP_URL", "").strip().rstrip("/")
    if explicit:
        return explicit + "/"
    domain = os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip()
    if domain:
        return f"https://{domain}/"
    return ""


def kuda_button():
    url = public_url()
    if not url.startswith("https://"):
        return None
    from telegram import InlineKeyboardButton, WebAppInfo

    return InlineKeyboardButton("Кьюда", web_app=WebAppInfo(url=url))


def _answer(message: str, history: list) -> dict:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return {"ok": False, "error": "ИИ пока не подключён. Добавь GEMINI_API_KEY."}
    contents = []
    for item in history[-8:]:
        if not isinstance(item, dict):
            continue
        role = "model" if item.get("role") == "model" else "user"
        text = str(item.get("text") or "")[:400]
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": message}]})
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={key}"
    )
    body = json.dumps(
        {
            "system_instruction": {"parts": [{"text": AI_SYSTEM_PROMPT}]},
            "contents": contents,
            "generationConfig": {"maxOutputTokens": 500},
        }
    ).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode())
    except HTTPError as exc:
        return {"ok": False, "error": f"ИИ не ответил ({exc.code})"}
    except URLError:
        return {"ok": False, "error": "ИИ сейчас недоступен. Попробуй чуть позже."}
    text = ""
    candidates = data.get("candidates") or []
    if candidates:
        parts = ((candidates[0].get("content") or {}).get("parts") or [])
        text = "".join(part.get("text", "") for part in parts).strip()
    if not text:
        text = "Что-то не получилось сформулировать ответ. Спроси ещё раз."
    return {"ok": True, "text": text[:4000]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, code: int, body, content_type: str) -> None:
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        rel = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        file = (ROOT / rel).resolve()
        root = ROOT.resolve()
        if not str(file).startswith(str(root)) or not file.is_file():
            self._send(404, "no", "text/plain; charset=utf-8")
            return
        kind = "text/html; charset=utf-8" if file.suffix == ".html" else "image/png"
        self._send(200, file.read_bytes(), kind)

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/api/kuda-chat":
            self._send(404, "no", "text/plain; charset=utf-8")
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 8000:
            self._send(413, "big", "text/plain; charset=utf-8")
            return
        try:
            payload = json.loads(self.rfile.read(length).decode())
        except json.JSONDecodeError:
            self._send(400, "bad", "text/plain; charset=utf-8")
            return
        message = str(payload.get("message") or "").strip()[:400]
        if not message:
            self._send(400, "empty", "text/plain; charset=utf-8")
            return
        history = payload.get("history") if isinstance(payload.get("history"), list) else []
        result = _answer(message, history)
        self._send(200, json.dumps(result, ensure_ascii=False), "application/json; charset=utf-8")


def start_kuda_server() -> None:
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, name="kuda-web", daemon=True).start()
