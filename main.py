"""
Vaakya Translator — FastAPI Backend
====================================
Run locally:
    pip install -r requirements.txt
    uvicorn main:app --reload --port 8000

Deploy to Railway / Render / Fly.io:
    Set environment variables from .env.example
    Start command: uvicorn main:app --host 0.0.0.0 --port $PORT
"""

import os
import logging
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

import translation_service as ts

# ── Setup ─────────────────────────────────────────────────────────────────────

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("vaakya")

# ── Rate limiter ──────────────────────────────────────────────────────────────

rate_limit_per_min = os.getenv("RATE_LIMIT", "30")
limiter = Limiter(key_func=get_remote_address)


# ── App lifecycle ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    provider = ts.get_provider()
    logger.info(f"Vaakya backend starting — provider: {provider}")
    if provider == "google_cloud" and not os.getenv("GOOGLE_CLOUD_API_KEY"):
        logger.warning(
            "TRANSLATION_PROVIDER=google_cloud but GOOGLE_CLOUD_API_KEY is not set! "
            "Will fall back to google_free."
        )
    yield
    logger.info("Vaakya backend shutting down")


# ── FastAPI app ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="Vaakya AI Translator API",
    description=(
        "Translation API for South Indian languages — "
        "Telugu, Kannada, Malayalam, Tamil, Hindi, English"
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── CORS ──────────────────────────────────────────────────────────────────────

allowed_origins_raw = os.getenv("ALLOWED_ORIGINS", "*")
if allowed_origins_raw == "*":
    allowed_origins = ["*"]
else:
    allowed_origins = [o.strip() for o in allowed_origins_raw.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# ── Request / Response models ─────────────────────────────────────────────────

class TranslateRequest(BaseModel):
    text: str
    source_lang: str = "auto"
    target_lang: str

    @field_validator("text")
    @classmethod
    def text_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Text cannot be empty")
        if len(v) > 5000:
            raise ValueError("Text too long — max 5000 characters")
        return v

    @field_validator("target_lang")
    @classmethod
    def validate_target(cls, v: str) -> str:
        if v not in ts.SUPPORTED_LANGS:
            raise ValueError(
                f"Unsupported target language '{v}'. "
                f"Valid options: {', '.join(sorted(ts.SUPPORTED_LANGS))}"
            )
        return v

    @field_validator("source_lang")
    @classmethod
    def validate_source(cls, v: str) -> str:
        if v != "auto" and v not in ts.SUPPORTED_LANGS:
            raise ValueError(
                f"Unsupported source language '{v}'. "
                f"Use 'auto' for detection, or one of: {', '.join(sorted(ts.SUPPORTED_LANGS))}"
            )
        return v


class TranslateResponse(BaseModel):
    translated: str
    source_lang: str
    target_lang: str
    detected_lang: str | None = None
    provider: str
    char_count: int


class LanguageInfo(BaseModel):
    code: str
    name: str
    native_name: str
    speech_locale: str


class HealthResponse(BaseModel):
    status: str
    provider: str
    version: str


# ── Exception handler ─────────────────────────────────────────────────────────

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled error on {request.url}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please try again."},
    )


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def root():
    return {
        "app": "Vaakya AI Translator",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
        "translate": "POST /api/translate",
        "languages": "GET /api/languages",
    }


@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint — use this to verify the server is running."""
    return HealthResponse(
        status="ok",
        provider=ts.get_provider(),
        version="1.0.0",
    )


@app.get(
    "/api/languages",
    response_model=list[LanguageInfo],
    tags=["Translation"],
    summary="List supported languages",
)
async def get_languages():
    """Returns all languages supported by Vaakya."""
    speech_locales = {
        "en": "en-US",
        "hi": "hi-IN",
        "te": "te-IN",
        "kn": "kn-IN",
        "ml": "ml-IN",
        "ta": "ta-IN",
    }
    native_names = {
        "en": "English",
        "hi": "हिन्दी",
        "te": "తెలుగు",
        "kn": "ಕನ್ನಡ",
        "ml": "മലയാളം",
        "ta": "தமிழ்",
    }
    return [
        LanguageInfo(
            code=code,
            name=name,
            native_name=native_names.get(code, name),
            speech_locale=speech_locales.get(code, "en-US"),
        )
        for code, name in ts.LANG_NAMES.items()
    ]


@app.post(
    "/api/translate",
    response_model=TranslateResponse,
    tags=["Translation"],
    summary="Translate text between supported languages",
)
@limiter.limit(f"{rate_limit_per_min}/minute")
async def translate_text(
    request: Request,
    body: TranslateRequest,
):
    """
    Translate text between any two supported languages.

    - **text**: Text to translate (max 5000 characters)
    - **source_lang**: Source language code (`en`, `hi`, `te`, `kn`, `ml`, `ta`) or `auto`
    - **target_lang**: Target language code (required, cannot be `auto`)

    Returns the translated text along with metadata.
    """
    try:
        result = await ts.translate(
            text=body.text,
            source_lang=body.source_lang,
            target_lang=body.target_lang,
        )
        return TranslateResponse(
            translated=result["translated"],
            source_lang=body.source_lang,
            target_lang=body.target_lang,
            detected_lang=result.get("detected_lang"),
            provider=result.get("provider", "unknown"),
            char_count=len(body.text),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Translation error: {e}", exc_info=True)
        raise HTTPException(
            status_code=503,
            detail="Translation service temporarily unavailable. Please try again.",
        )


@app.post(
    "/api/detect",
    tags=["Translation"],
    summary="Detect language of input text",
)
@limiter.limit(f"{rate_limit_per_min}/minute")
async def detect_language(request: Request, body: dict):
    """Detect the language of the provided text."""
    text = body.get("text", "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text cannot be empty")
    detected = ts.detect_language(text)
    return {
        "detected_lang": detected,
        "lang_name": ts.LANG_NAMES.get(detected, "Unknown") if detected else None,
    }


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host=host, port=port, reload=True)
