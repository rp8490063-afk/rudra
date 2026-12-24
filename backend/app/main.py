from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import secrets
from pathlib import Path
from time import time
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from httpx import HTTPError
from pydantic import BaseModel, Field, model_validator
from starlette.responses import JSONResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import (
    APP_ENV,
    ADMIN_PASSWORD_HASH,
    AUTH_SECRET_KEY,
    CORS_ORIGINS,
    GEMINI_API_KEY,
    GEMINI_MODEL,
)
from . import database
from .owner_password import verify_password

load_dotenv()
logger = logging.getLogger(__name__)


class RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        if not path.startswith("/api/"):
            await self.app(scope, receive, send)
            return

        max_bytes = MAX_CHAT_BODY_BYTES if path == "/api/chat/upload" else 256 * 1024
        headers = dict(scope["headers"])
        try:
            content_length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            content_length = max_bytes + 1
        if content_length > max_bytes:
            await self._reject(send)
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > max_bytes:
                await self._reject(send)
                return
            if not message.get("more_body", False):
                break

        replayed = False

        async def replay_body() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay_body, send)

    @staticmethod
    async def _reject(send: Send) -> None:
        body = b'{"detail":"Request body exceeds the allowed size."}'
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


app = FastAPI(
    title="RUDE AI",
    docs_url=None if APP_ENV == "production" else "/docs",
    redoc_url=None if APP_ENV == "production" else "/redoc",
)

app.add_middleware(RequestBodyLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)

database.init_database()

class ChatRequest(BaseModel):
    conversation_id: int | None = Field(default=None, ge=1)
    message: str = Field(max_length=20_000)
    tool: Literal["chat", "writing", "study", "code"] = "chat"
    agent: Literal["nova", "scribe", "scholar", "cipher", "vision"] = "nova"
    response_language: str = Field(default="auto", max_length=60, pattern=r"^[\w -]+$")


class AdminLoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class AdminSettingsUpdate(BaseModel):
    model: str = Field(pattern=r"^gemini-[A-Za-z0-9._-]{1,80}$")
    common_instructions: str = Field(max_length=2000)
    response_language: str = Field(min_length=2, max_length=60, pattern=r"^[\w -]+$")
    tool_instructions: dict[str, str] = Field(
        default_factory=lambda: TOOL_PROMPTS.copy()
    )
    agent_instructions: dict[str, str] = Field(
        default_factory=lambda: {
            agent_id: config["prompt"]
            for agent_id, config in AGENT_CONFIG.items()
        }
    )

    @model_validator(mode="after")
    def validate_instructions(self):
        if set(self.tool_instructions) != set(TOOL_PROMPTS):
            raise ValueError("Tool instructions must match the supported tools.")
        if set(self.agent_instructions) != set(AGENT_CONFIG):
            raise ValueError("Agent instructions must match the supported agents.")
        if any(
            len(instruction) > 2000
            for instruction in (*self.tool_instructions.values(), *self.agent_instructions.values())
        ):
            raise ValueError("Each instruction must be 2000 characters or fewer.")
        return self


TOOL_PROMPTS = {
    "chat": "You are a helpful general AI assistant.",
    "writing": "You are a writing assistant. Help with emails, essays, translation, and writing in English, Hindi, or Hinglish. Produce clear, polished, original text.",
    "study": "You are a study tutor. Give simple explanations, examples, memory aids, and short quizzes. Ask before generating a long quiz.",
    "code": "You are a coding assistant. Write, explain, review, and fix code. Include concise explanations and working examples.",
}

AGENT_CONFIG = {
    "nova": {"name": "Nova", "plan": "free", "prompt": "You are Nova, a fast and accurate general assistant."},
    "scribe": {"name": "Scribe", "plan": "spark", "prompt": "You are Scribe, a premium writing agent. Produce polished emails, essays, translations and multilingual Hinglish content."},
    "scholar": {"name": "Scholar", "plan": "spark", "prompt": "You are Scholar, a premium study agent. Explain clearly, give examples and generate progressive quizzes."},
    "cipher": {"name": "Cipher", "plan": "pro", "prompt": "You are Cipher, a premium software engineer agent. Write, explain, debug and optimize secure code."},
    "vision": {"name": "Vision", "plan": "ultra", "prompt": "You are Vision, a premium multimodal agent for images and PDF documents. Analyze accurately and clearly state uncertainty."},
}

SESSION_TTL_SECONDS = 60 * 60 * 24 * 30
SESSION_COOKIE = "__Host-rude_session" if APP_ENV == "production" else "rude_session"
ADMIN_COOKIE = "__Host-rude_admin" if APP_ENV == "production" else "rude_admin"
ADMIN_SESSION_TTL_SECONDS = 60 * 60
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_CHAT_BODY_BYTES = MAX_UPLOAD_BYTES + 256 * 1024
ALLOWED_IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"RIFF", "image/webp"),
)


def _sign_session(payload: str) -> str:
    return hmac.new(
        AUTH_SECRET_KEY.encode("utf-8"),
        payload.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()


def _new_session_id() -> str:
    return secrets.token_urlsafe(32)


def _read_session(cookie_value: str | None) -> str | None:
    if not cookie_value:
        return None
    try:
        session_id, expires, signature = cookie_value.split(".", 2)
        payload = f"{session_id}.{expires}"
        if not hmac.compare_digest(signature, _sign_session(payload)):
            return None
        if int(expires) < int(time()):
            return None
        if len(session_id) < 32:
            return None
        return session_id
    except (ValueError, TypeError):
        return None


def _admin_ticket(principal_id: str, expires: int) -> str:
    payload = f"admin.{principal_id}.{expires}"
    return f"{payload}.{_sign_session(payload)}"


def _is_admin(request: Request) -> bool:
    cookie_value = request.cookies.get(ADMIN_COOKIE, "")
    try:
        role, principal_id, expires, signature = cookie_value.split(".", 3)
        payload = f"{role}.{principal_id}.{expires}"
        return (
            role == "admin"
            and hmac.compare_digest(signature, _sign_session(payload))
            and hmac.compare_digest(principal_id, request.state.principal_id)
            and int(expires) >= int(time())
        )
    except (ValueError, TypeError):
        return False


def _require_admin(request: Request) -> None:
    if not _is_admin(request):
        raise HTTPException(status_code=401, detail="Owner login required.")


DEFAULT_ASSISTANT_SETTINGS = {
    "model": GEMINI_MODEL,
    "common_instructions": "",
    "response_language": "auto",
    "tool_instructions": TOOL_PROMPTS.copy(),
    "agent_instructions": {
        agent_id: config["prompt"] for agent_id, config in AGENT_CONFIG.items()
    },
}


def get_assistant_settings() -> dict:
    encoded = database.get_setting("assistant")
    if encoded is None:
        return DEFAULT_ASSISTANT_SETTINGS.copy()
    settings = json.loads(encoded)
    if not isinstance(settings, dict) or set(settings) != set(DEFAULT_ASSISTANT_SETTINGS):
        raise RuntimeError("Stored RUDE AI settings are invalid.")
    return settings


def _rate_limited(buckets: list[tuple[str, int]], window_seconds: int) -> bool:
    return database.is_rate_limited(buckets, window_seconds)


@app.middleware("http")
async def protect_requests(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in CORS_ORIGINS:
        return JSONResponse(status_code=403, content={"detail": "Origin is not allowed."})

    session_id = _read_session(request.cookies.get(SESSION_COOKIE))
    fresh_session = session_id is None
    if fresh_session:
        session_id = _new_session_id()
    request.state.principal_id = session_id

    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        client_ip = request.client.host if request.client else "unknown"
        buckets = [(f"session:{session_id}", 120), (f"ip:{client_ip}", 300)]
        if request.url.path in ("/api/chat", "/api/chat/upload"):
            buckets.append((f"chat:{session_id}", 20))
        if _rate_limited(buckets, 60):
            response = JSONResponse(
                status_code=429,
                content={"detail": "Bahut saare requests ho gaye. Thoda ruk kar dobara try karein."},
                headers={"Retry-After": "60"},
            )
        else:
            response = await call_next(request)
    else:
        response = await call_next(request)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
    response.headers["Cache-Control"] = "no-store"
    if APP_ENV == "production":
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'self'; object-src 'none'; "
            "frame-ancestors 'none'; form-action 'self'; "
            "script-src 'self'; style-src 'self'; "
            "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'"
        )

    if fresh_session:
        expiry = int(time()) + SESSION_TTL_SECONDS
        payload = f"{session_id}.{expiry}"
        response.set_cookie(
            SESSION_COOKIE,
            f"{payload}.{_sign_session(payload)}",
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            secure=APP_ENV == "production",
            samesite="strict",
            path="/",
        )
    return response


def get_subscription(principal_id: str) -> dict:
    row = database.get_subscription_record(principal_id)
    if not row:
        return {"plan": "free", "cycle": "monthly", "active": False, "expires_at": None}
    subscription = dict(row)
    if subscription["active"] and subscription["expires_at"]:
        try:
            expires_at = datetime.fromisoformat(subscription["expires_at"])
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at < datetime.now(timezone.utc):
                subscription["active"] = False
                subscription["plan"] = "free"
        except ValueError:
            subscription["active"] = False
            subscription["plan"] = "free"
    return subscription


def plan_allows(plan: str, required_plan: str) -> bool:
    rank = {"free": 0, "spark": 1, "pro": 2, "ultra": 3}
    return rank.get(plan, 0) >= rank.get(required_plan, 0)


@app.get("/api/plans")
def plans():
    return {
        "plans": [
            {"id": "free", "name": "Free", "monthly": 0, "yearly": 0, "agents": ["nova"]},
            {"id": "spark", "name": "Spark", "monthly": 50, "yearly": 500, "agents": ["nova", "scribe", "scholar"]},
            {"id": "pro", "name": "Pro", "monthly": 150, "yearly": 1500, "agents": ["nova", "scribe", "scholar", "cipher"]},
            {"id": "ultra", "name": "Ultra", "monthly": 500, "yearly": 5000, "agents": ["nova", "scribe", "scholar", "cipher", "vision"]},
        ]
    }


@app.get("/api/subscription")
def subscription(request: Request):
    return get_subscription(request.state.principal_id)


@app.post("/api/admin/login")
def admin_login(payload: AdminLoginRequest, request: Request, response: Response):
    client_ip = request.client.host if request.client else "unknown"
    if _rate_limited(
        [
            (f"admin-login-ip:{client_ip}", 5),
            (f"admin-login-session:{request.state.principal_id}", 5),
        ],
        60,
    ):
        raise HTTPException(
            status_code=429,
            detail="Bahut login attempts hue. 1 minute baad try karein.",
            headers={"Retry-After": "60"},
        )
    if not ADMIN_PASSWORD_HASH:
        raise HTTPException(
            status_code=503,
            detail="Owner login disabled hai. Private .env mein ADMIN_PASSWORD_HASH set karein.",
        )
    if not verify_password(payload.password, ADMIN_PASSWORD_HASH):
        raise HTTPException(status_code=401, detail="Password sahi nahi hai.")

    expires = int(time()) + ADMIN_SESSION_TTL_SECONDS
    response.set_cookie(
        ADMIN_COOKIE,
        _admin_ticket(request.state.principal_id, expires),
        max_age=ADMIN_SESSION_TTL_SECONDS,
        httponly=True,
        secure=APP_ENV == "production",
        samesite="strict",
        path="/",
    )
    return {"ok": True, "expires_at": expires}


@app.post("/api/admin/logout")
def admin_logout(response: Response):
    response.delete_cookie(
        ADMIN_COOKIE,
        httponly=True,
        secure=APP_ENV == "production",
        samesite="strict",
        path="/",
    )
    return {"ok": True}


@app.get("/api/admin/settings")
def admin_settings(request: Request):
    _require_admin(request)
    return get_assistant_settings()


@app.put("/api/admin/settings")
def update_admin_settings(
    payload: AdminSettingsUpdate,
    request: Request,
):
    _require_admin(request)
    settings = payload.model_dump()
    encoded = json.dumps(settings, ensure_ascii=True, separators=(",", ":"))
    database.save_setting("assistant", encoded)
    return settings


@app.get("/api/health")
def health():
    database.check_database_health()
    return {"status": "ok"}


@app.get("/api/conversations")
def list_conversations(request: Request):
    return database.list_conversations(request.state.principal_id)


@app.get("/api/conversations/{conversation_id}/messages")
def get_messages(conversation_id: int, request: Request):
    messages = database.get_conversation_messages(
        conversation_id,
        request.state.principal_id,
    )
    if messages is None:
        raise HTTPException(status_code=404, detail="Chat nahi mila.")
    return messages


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, request: Request):
    if not database.delete_conversation(conversation_id, request.state.principal_id):
        raise HTTPException(status_code=404, detail="Chat nahi mila.")
    return {"ok": True}


@app.post("/api/chat")
def chat(payload: ChatRequest, request: Request):
    return process_chat(
        request=request,
        conversation_id=payload.conversation_id,
        message=payload.message,
        tool=payload.tool,
        agent=payload.agent,
        response_language=payload.response_language,
    )


@app.post("/api/chat/upload")
async def chat_upload(
    request: Request,
    conversation_id: int | None = Form(None),
    message: str = Form(""),
    tool: str = Form("chat"),
    agent: str = Form("nova"),
    response_language: str = Form("auto"),
    file: UploadFile | None = File(None),
):
    file_bytes = await file.read(MAX_UPLOAD_BYTES + 1) if file else None
    if file_bytes and len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="File bahut badi hai. 10 MB se chhoti file use karein.",
        )
    return process_chat(
        request=request,
        conversation_id=conversation_id,
        message=message,
        tool=tool,
        agent=agent,
        response_language=response_language,
        file_bytes=file_bytes,
        file_name=file.filename if file else None,
        mime_type=file.content_type if file else None,
    )


def process_chat(
    request: Request,
    conversation_id: int | None,
    message: str,
    tool: str = "chat",
    agent: str = "nova",
    response_language: str = "auto",
    file_bytes: bytes | None = None,
    file_name: str | None = None,
    mime_type: str | None = None,
):
    agent_config = AGENT_CONFIG.get(agent)
    if not agent_config:
        raise HTTPException(status_code=400, detail="Unknown AI agent.")
    if tool not in TOOL_PROMPTS:
        raise HTTPException(status_code=400, detail="Unknown assistant tool.")
    if len(response_language) > 60 or not all(
        character.isalpha() or character.isspace() or character == "-"
        for character in response_language
    ):
        raise HTTPException(status_code=400, detail="Language name is invalid.")
    subscription = get_subscription(request.state.principal_id)
    if subscription["active"] and not plan_allows(subscription["plan"], agent_config["plan"]):
        raise HTTPException(
            status_code=403,
            detail=f"{agent_config['name']} {agent_config['plan'].title()} plan mein available hai.",
        )
    if not subscription["active"] and agent_config["plan"] != "free":
        raise HTTPException(
            status_code=402,
            detail=f"{agent_config['name']} premium agent hai. Plan upgrade karein.",
        )

    message = message.strip()
    if not message and not file_bytes:
        raise HTTPException(status_code=400, detail="Kuch likhein to chat start karein.")

    if file_bytes:
        detected_mime = None
        if file_bytes.startswith(b"%PDF-"):
            detected_mime = "application/pdf"
        else:
            for signature, candidate_mime in ALLOWED_IMAGE_SIGNATURES:
                if file_bytes.startswith(signature) and (
                    candidate_mime != "image/webp"
                    or len(file_bytes) >= 12 and file_bytes[8:12] == b"WEBP"
                ):
                    detected_mime = candidate_mime
                    break
        if not detected_mime or mime_type != detected_mime:
            raise HTTPException(
                status_code=400,
                detail="Valid PNG, JPEG, GIF, WebP image ya PDF file upload karein.",
            )
        mime_type = detected_mime
        message = message or "Is uploaded file ke baare mein bataiye."

    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="AI abhi configure nahi hua. Server mein GEMINI_API_KEY set karein.",
        )

    conversation_id, history_rows = database.prepare_chat(
        request.state.principal_id,
        conversation_id,
        message,
    )
    if conversation_id is None:
        raise HTTPException(status_code=404, detail="Chat nahi mila.")

    history = [
        {"role": "user" if row["role"] == "user" else "model", "parts": [{"text": row["content"]}]}
        for row in reversed(history_rows)
    ]

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        settings = get_assistant_settings()
        prompt = (
            f"{settings['agent_instructions'][agent]}\n"
            f"{settings['tool_instructions'][tool]}"
        )
        if settings["common_instructions"]:
            prompt += f"\nOwner instructions: {settings['common_instructions']}"
        selected_language = (
            response_language
            if response_language.lower() != "auto"
            else settings["response_language"]
        )
        if selected_language.lower() == "auto":
            prompt += "\nDetect the language of the user's latest message and answer naturally in that same language."
        else:
            prompt += f"\nAnswer in {selected_language}."
        if file_bytes:
            attachment = types.Part.from_bytes(
                data=file_bytes,
                mime_type=mime_type,
            )
            contents = history[:-1] + [
                types.Content(
                    role="user",
                    parts=[types.Part(text=message), attachment],
                )
            ]
        else:
            contents = history
        response = client.models.generate_content(
            model=settings["model"],
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=prompt,
                max_output_tokens=4096,
            ),
        )
        answer = response.text or "Maaf kijiye, mujhe koi jawab nahi mila."
    except (genai_errors.APIError, HTTPError) as error:
        logger.error("Gemini request failed: %s", type(error).__name__)
        raise HTTPException(
            status_code=502,
            detail="AI answer generate nahi ho paaya. Please dobara try karein.",
        )

    database.add_message(conversation_id, "assistant", answer)

    return {"conversation_id": conversation_id, "answer": answer}


@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)
def api_not_found(path: str):
    raise HTTPException(status_code=404, detail="API endpoint nahi mila.")


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if APP_ENV == "production" and not FRONTEND_DIST.is_dir():
    raise RuntimeError("Production frontend build is missing.")
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
