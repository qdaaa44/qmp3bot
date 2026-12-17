"""Мини-приложение Кьюда рядом с ботом Q.mp3.

Не трогает команды бота. Из bot.py вызываются только две вещи:
start_kuda_server() один раз в main() и kuda_button() в клавиатуре меню.
"""

import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent / "miniapp"

AI_SYSTEM_PROMPT = """Ты — Кьюда, живой персонаж мини-приложения Q.mp3. Общайся на русском, коротко, естественно, с характером и лёгким уместным матом.
Пользователь может не отдавать прямую команду: понимай намёки, контекст, просьбы и разговорные формулировки. Например, «что-то дымка захотелось», «зажги свою сигарету» → smoke; «дай вокалу жизнь», «устроим концерт», «покажи как поёшь» → sing; «я вымотался, давай отдохнём» если обращено к тебе → sleep. Не запускай действие, если пользователь просто обсуждает его или задаёт вопрос о нём.
Верни СТРОГО JSON без markdown: {"reply":"короткая реплика Кьюды", "action":"одно действие или null"}.
Доступные action: smoke, sing, sleep, wake, happy, angry, sad, walk, jump, dance, eat, sit, stretch, laugh, surprised. Если просьба не подходит под действие — action null.
Не утверждай, что действие выполнено, если action null. Не выдумывай новые действия. Для «спой» используй sing. Для курения — smoke.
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


def _local_action(message: str):
    """Fast deterministic matching for common direct and colloquial commands."""
    t = message.lower().replace('ё', 'е').strip()
    patterns = [
        ("sing", r"\b(спой|пой|попо(и|й)|запо(и|й)|выступи|концерт|на сцену|покажи вокал)\b|давай песн|хочу услышать как ты поешь|покажи как поешь|покажи как ты поешь"),
        ("smoke", r"\b(покури|кури|закури|перекур|сигаретк|затянись|пыхни)\b|хочу чтобы ты покурил|может покурим|пора курить|дымни"),
        ("sleep", r"\b(поспи|спи|посап|ложись|отдыхай|вздремни)\b|иди спать|пора спать|отдохни немного"),
        ("dance", r"\b(потанцуй|танцуй|станцуй|двигайся под бит)\b|покажи танец|покажи как ты танцуешь|покажи как танцуешь"),
        ("jump", r"\b(прыгни|прыгай|подпрыгни|скакни)\b"),
        ("walk", r"\b(погуляй|пройдись|походи|прогуляйся|походи туда)\b"),
        ("eat", r"\b(поешь|кушай|перекуси|съешь|покушай)\b"),
        ("happy", r"\b(радуйся|улыбнись|будь счастлив|повеселись)\b|покажи радость"),
        ("angry", r"\b(разозлись|злись|разозли|покажи злость)\b"),
        ("sad", r"\b(грусти|загрусти|погрусти|покажи грусть)\b"),
        ("sit", r"\b(сядь|присядь|посиди)\b"),
        ("stretch", r"\b(потянись|разомнись|встань|развернись)\b"),
        ("wake", r"\b(проснись|просыпайся|подъем|поднимайся)\b"),
        ("laugh", r"\b(посмейся|смейся|рассмеши|поржи)\b"),
        ("surprised", r"\b(удивись|удивляйся|покажи удивление)\b"),
    ]
    for action, pattern in patterns:
        if re.search(pattern, t):
            return action
    return None


def _answer(message: str, history: list) -> dict:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    local_action = _local_action(message)
    # Прямые и известные разговорные команды выполняем локально: они не
    # должны зависеть от доступности Gemini или корректности названия модели.
    if local_action:
        direct_replies = {
            "sing": "*Кьюда ухмыляется и выходит к микрофону.* Сейчас будет концерт.",
            "smoke": "*Кьюда прикуривает и довольно пыхтит.*",
            "sleep": "*Кьюда устраивается поудобнее и закрывает глаза.*",
            "dance": "*Кьюда ловит ритм и начинает танцевать.*",
            "jump": "*Кьюда подпрыгивает!*",
            "walk": "*Кьюда отправляется прогуляться.*",
            "eat": "*Кьюда принимается что-то жевать.*",
            "happy": "*Кьюда довольно подпрыгивает от радости.*",
            "angry": "*Кьюда сердито фыркает.*",
            "sad": "*Кьюда опускает голову и грустит.*",
            "sit": "*Кьюда усаживается поудобнее.*",
            "stretch": "*Кьюда сладко потягивается.*",
            "wake": "*Кьюда просыпается и потирает глаза.*",
            "laugh": "*Кьюда начинает смеяться.*",
            "surprised": "*Кьюда удивлённо смотрит.*",
        }
        return {"ok": True, "text": direct_replies.get(local_action, "*Кьюда реагирует.*"), "action": local_action}
    if not key:
        return {"ok": True, "text": "*смотрит на тебя* Я пока не подключён к ИИ, но прямые действия уже понимаю.", "action": None}
    contents = []
    for item in history[-8:]:
        if not isinstance(item, dict):
            continue
        role = "model" if item.get("role") == "model" else "user"
        text = str(item.get("text") or "")[:400]
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": message}]})
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={key}"
    )
    body = json.dumps({
        "system_instruction": {"parts": [{"text": AI_SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": 180,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "reply": {"type": "STRING"},
                    "action": {"type": "STRING", "nullable": True,
                          "enum": ["smoke", "sing", "sleep", "wake", "happy", "angry", "sad", "walk", "jump", "dance", "eat", "sit", "stretch", "laugh", "surprised"]}
                },
                "required": ["reply", "action"]
            }
        }
    }).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=22) as response:
            data = json.loads(response.read().decode())
    except HTTPError as exc:
        return {"ok": False, "error": f"ИИ не ответил ({exc.code})", "action": local_action}
    except (URLError, TimeoutError):
        return {"ok": False, "error": "ИИ сейчас недоступен. Попробуй чуть позже.", "action": local_action}
    parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
    raw = "".join(part.get("text", "") for part in parts).strip()
    try:
        parsed = json.loads(raw)
        reply = str(parsed.get("reply") or "*смотрит на тебя*")[:500]
        action = parsed.get("action")
        allowed = {"smoke", "sing", "sleep", "happy", "angry", "sad", "walk", "jump", "dance", "eat", "sit", "stretch"}
        if action not in allowed:
            action = None
        # Explicit local patterns take priority over a vague model guess.
        action = local_action or action
        return {"ok": True, "text": reply, "action": action}
    except (json.JSONDecodeError, AttributeError, TypeError):
        return {"ok": True, "text": raw[:500] or "*не расслышал*", "action": local_action}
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
        mime_types = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".svg": "image/svg+xml",
        }
        kind = mime_types.get(file.suffix.lower(), "application/octet-stream")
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
        try:
            result = _answer(message, history)
        except Exception as exc:
            # Keep the Mini App responsive and return a readable diagnostic.
            result = {"ok": False, "error": f"Ошибка обработки сообщения: {type(exc).__name__}", "action": None}
        self._send(200, json.dumps(result, ensure_ascii=False), "application/json; charset=utf-8")


def start_kuda_server() -> None:
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, name="kuda-web", daemon=True).start()
