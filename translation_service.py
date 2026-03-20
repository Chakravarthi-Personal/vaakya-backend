"""
Translation service — supports multiple providers:
  1. google_free   : deep-translator GoogleTranslator (free, no API key)
  2. google_cloud  : Official Google Cloud Translation REST API
  3. mymemory      : MyMemory free API (no key, 5K chars/day)
"""

import os
import httpx
import logging
from deep_translator import GoogleTranslator
from langdetect import detect, LangDetectException

logger = logging.getLogger(__name__)

# ── Language code mapping ────────────────────────────────────────────────────
# Our app uses ISO 639-1 codes; some providers need different codes
LANG_MAP = {
    "en": "english",
    "hi": "hindi",
    "te": "telugu",
    "kn": "kannada",
    "ml": "malayalam",
    "ta": "tamil",
    "auto": "auto",
}

SUPPORTED_LANGS = {"en", "hi", "te", "kn", "ml", "ta"}

LANG_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "ta": "Tamil",
}


def get_provider() -> str:
    return os.getenv("TRANSLATION_PROVIDER", "google_free").lower()


# ── Language detection ───────────────────────────────────────────────────────

def detect_language(text: str) -> str | None:
    """Detect language code from text. Returns None if detection fails."""
    try:
        code = detect(text)
        # langdetect returns zh-cn, zh-tw etc — normalise
        if code.startswith("zh"):
            return "zh"
        return code
    except LangDetectException:
        return None


# ── Provider: Google Free (via deep-translator) ──────────────────────────────

def translate_google_free(text: str, source: str, target: str) -> dict:
    """
    Uses deep-translator which wraps Google Translate's free endpoint.
    No API key required. Rate limited by IP (~100 req/hour).
    """
    src = "auto" if source == "auto" else source
    translator = GoogleTranslator(source=src, target=target)
    translated = translator.translate(text)
    if not translated:
        raise ValueError("Empty response from Google Translate")

    detected = None
    if source == "auto":
        try:
            detected = detect_language(text)
        except Exception:
            pass

    return {
        "translated": translated,
        "detected_lang": detected,
        "provider": "google_free",
    }


# ── Provider: Google Cloud Translation API ───────────────────────────────────

async def translate_google_cloud(text: str, source: str, target: str) -> dict:
    """
    Uses Google Cloud Translation REST API v2.
    Requires GOOGLE_CLOUD_API_KEY in .env
    Free tier: 500,000 characters/month
    """
    api_key = os.getenv("GOOGLE_CLOUD_API_KEY", "")
    if not api_key:
        raise ValueError(
            "GOOGLE_CLOUD_API_KEY not set. "
            "Add it to .env or switch TRANSLATION_PROVIDER to google_free"
        )

    url = "https://translation.googleapis.com/language/translate/v2"
    params = {"key": api_key}
    payload = {
        "q": text,
        "target": target,
        "format": "text",
    }
    if source != "auto":
        payload["source"] = source

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(url, params=params, json=payload)
        resp.raise_for_status()
        data = resp.json()

    translation_data = data["data"]["translations"][0]
    detected = translation_data.get("detectedSourceLanguage")

    return {
        "translated": translation_data["translatedText"],
        "detected_lang": detected,
        "provider": "google_cloud",
    }


# ── Provider: MyMemory Free API ───────────────────────────────────────────────

async def translate_mymemory(text: str, source: str, target: str) -> dict:
    """
    MyMemory free translation API.
    No key needed: 5,000 chars/day
    With email: 50,000 chars/day
    """
    if source == "auto":
        detected = detect_language(text)
        src = detected or "en"
    else:
        src = source

    lang_pair = f"{src}|{target}"
    params: dict = {"q": text, "langpair": lang_pair}

    email = os.getenv("MYMEMORY_EMAIL", "")
    if email:
        params["de"] = email

    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            "https://api.mymemory.translated.net/get", params=params
        )
        resp.raise_for_status()
        data = resp.json()

    if data.get("responseStatus") != 200:
        raise ValueError(
            f"MyMemory error: {data.get('responseDetails', 'Unknown error')}"
        )

    translated = data["responseData"]["translatedText"]
    detected_out = src if source == "auto" else None

    return {
        "translated": translated,
        "detected_lang": detected_out,
        "provider": "mymemory",
    }


# ── Main dispatcher ───────────────────────────────────────────────────────────

async def translate(text: str, source_lang: str, target_lang: str) -> dict:
    """
    Dispatch translation to the configured provider.
    Falls back to google_free if the configured provider fails.
    """
    if not text or not text.strip():
        raise ValueError("Input text cannot be empty")

    if len(text) > 5000:
        raise ValueError("Text too long — maximum 5000 characters")

    if target_lang not in SUPPORTED_LANGS:
        raise ValueError(
            f"Unsupported target language: {target_lang}. "
            f"Supported: {', '.join(SUPPORTED_LANGS)}"
        )

    if source_lang != "auto" and source_lang not in SUPPORTED_LANGS:
        raise ValueError(f"Unsupported source language: {source_lang}")

    # Same language — return as-is
    if source_lang == target_lang and source_lang != "auto":
        return {
            "translated": text,
            "detected_lang": source_lang,
            "provider": "passthrough",
        }

    provider = get_provider()
    logger.info(
        f"Translating [{source_lang} → {target_lang}] "
        f"via {provider} | {len(text)} chars"
    )

    try:
        if provider == "google_cloud":
            return await translate_google_cloud(text, source_lang, target_lang)
        elif provider == "mymemory":
            return await translate_mymemory(text, source_lang, target_lang)
        else:
            # Default: google_free
            return translate_google_free(text, source_lang, target_lang)

    except Exception as primary_err:
        logger.warning(
            f"Primary provider ({provider}) failed: {primary_err}. "
            f"Falling back to google_free."
        )
        # Fallback to google_free
        if provider != "google_free":
            try:
                return translate_google_free(text, source_lang, target_lang)
            except Exception as fallback_err:
                logger.error(f"Fallback also failed: {fallback_err}")
                raise ValueError(
                    f"Translation failed: {fallback_err}"
                ) from fallback_err
        else:
            raise ValueError(f"Translation failed: {primary_err}") from primary_err
