"""Network layer for the Blender AI Agent add-on.

Standard library only on purpose: the unofficial Blender Android port does not
ship ``requests``, so every call goes through ``urllib``.

Two providers are supported:

* ``gemini``  - Google AI Studio / Gemini API (the default)
* ``openai``  - any OpenAI-compatible ``/chat/completions`` endpoint
"""

import base64
import json
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request

from . import certs

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
OPENAI_DEFAULT_BASE = "https://api.openai.com/v1"

LIST_TIMEOUT = 30
CHAT_TIMEOUT = 180

# Model ids that are clearly not "chat about a scene and write bpy code" models.
# The models list endpoint does not report input modalities, so vision support is
# inferred from the id. Everything else is kept and offered to the user.
_NOT_CHAT = (
    "embedding",
    "embed-",
    "aqa",
    "imagen",
    "veo",
    "tts",
    "native-audio",
    "live",
    "whisper",
    "dall-e",
    "moderation",
    "audio",
)

_HINTS = {
    "auth": "The API key is wrong or inactive. Get a new key from AI Studio and paste it again.",
    "quota": "The free limit is used up. Wait a minute or two, then send again.",
    "model": "That model is not available for this key. Pick another model.",
    "blocked": "The model refused to answer (safety filter). Try a different request.",
    "network": "No internet, or the server could not be reached.",
    "offline": "No internet connection. Check the phone's data or wifi, then try again.",
    "dns": "No internet, or the phone could not look up the server name (DNS).",
    "tls": (
        "The phone's Python would not trust the server's certificate, so nothing was "
        "sent. This add-on tried certifi, the system store and its own bundled list."
    ),
    "timeout": "The server took too long to answer. Try again.",
    "server": "The server is having trouble. Try again in a little while.",
    "empty": "The model returned an empty reply. Send it again.",
    "image": "The photo could not be read. Try another photo.",
    "other": "Something went wrong.",
}


class ApiError(Exception):
    """An API failure with a plain-English message ready for the chat panel."""

    def __init__(self, message, kind="other", status=None):
        super().__init__(message)
        self.kind = kind
        self.status = status

    def friendly(self):
        hint = _HINTS.get(self.kind, _HINTS["other"])
        detail = (str(self) or "").strip().replace("\n", " ")
        if len(detail) > 160:
            detail = detail[:157] + "..."
        return hint if not detail else "%s (%s)" % (hint, detail)


# --------------------------------------------------------------------------- #
# low level
# --------------------------------------------------------------------------- #

def _open(url, body=None, headers=None, timeout=CHAT_TIMEOUT):
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", "BlenderAIAgent/1.0")
    for key, value in (headers or {}).items():
        request.add_header(key, value)

    label = ""
    for _attempt in range(len(certs.candidates()) + 1):
        context, label = certs.context()
        try:
            with urllib.request.urlopen(
                request, timeout=timeout, context=context
            ) as response:
                raw = response.read()
            break
        except urllib.error.HTTPError as exc:
            raw = b""
            try:
                raw = exc.read()
            except Exception:
                pass
            raise _error_from_http(exc.code, raw)
        except Exception as exc:  # ssl, dns, timeouts, refused connections
            error = _classify(exc, label)
            # A certificate store that cannot verify the server is not fatal:
            # move on to the next one instead of giving up or going unverified.
            if error.kind == "tls" and certs.invalidate():
                continue
            raise error
    else:
        raise ApiError("no certificate store could be used", kind="tls")

    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        raise ApiError(raw[:200].decode("utf-8", "replace"), kind="other")


def _classify(exc, label=""):
    """Name the real cause: no internet, DNS, TLS, timeout, or an HTTP error."""
    reason = getattr(exc, "reason", exc)
    text = str(reason) or str(exc) or exc.__class__.__name__
    note = " (certificates: %s)" % label if label else ""

    if isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in text:
        return ApiError(text + note, kind="tls")
    if isinstance(reason, ssl.SSLError) or "SSL" in text or "TLS" in text:
        return ApiError(text + note, kind="tls")
    if isinstance(reason, socket.gaierror):
        return ApiError(text, kind="dns")
    lowered = text.lower()
    if "name or service not known" in lowered or "name resolution" in lowered:
        return ApiError(text, kind="dns")
    if "nodename nor servname" in lowered or "getaddrinfo" in lowered:
        return ApiError(text, kind="dns")
    if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in lowered:
        return ApiError(text, kind="timeout")
    return ApiError(text, kind="offline")


def _error_from_http(code, raw):
    text = raw.decode("utf-8", "replace") if raw else ""
    message = ""
    try:
        payload = json.loads(text)
        error = payload.get("error") or {}
        message = error.get("message") or error.get("status") or ""
    except Exception:
        message = text[:200]

    lowered = message.lower()
    if code in (401, 403):
        kind = "auth"
    elif code == 429:
        kind = "quota"
    elif code == 404:
        kind = "model"
    elif code >= 500:
        kind = "server"
    elif code == 400 and ("api key" in lowered or "api_key" in lowered):
        kind = "auth"
    elif code == 400:
        kind = "other"
    else:
        kind = "other"
    return ApiError(message or ("HTTP %s" % code), kind=kind, status=code)


def _is_chat_model(model_id):
    lowered = model_id.lower()
    return not any(token in lowered for token in _NOT_CHAT)


# --------------------------------------------------------------------------- #
# models
# --------------------------------------------------------------------------- #

def list_models(provider, api_key, base_url=None):
    """Return ``[{'id', 'label', 'vision'}]`` from the provider's real list."""
    provider = (provider or "gemini").lower()
    if provider == "gemini":
        url = "%s/models?pageSize=200&key=%s" % (
            GEMINI_BASE,
            urllib.parse.quote(api_key or "", safe=""),
        )
        payload = _open(url, timeout=LIST_TIMEOUT)
        out = []
        for model in payload.get("models", []):
            name = model.get("name", "")
            model_id = name.split("/", 1)[-1] if name else ""
            if not model_id:
                continue
            methods = model.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            if not _is_chat_model(model_id):
                continue
            out.append(
                {
                    "id": model_id,
                    "label": model.get("displayName") or model_id,
                    "vision": True,
                    "desc": (model.get("description") or "")[:200],
                }
            )
        out.sort(key=lambda m: m["id"])
        return out

    base = (base_url or OPENAI_DEFAULT_BASE).rstrip("/")
    payload = _open(
        base + "/models",
        headers={"Authorization": "Bearer %s" % (api_key or "")},
        timeout=LIST_TIMEOUT,
    )
    out = []
    for model in payload.get("data", []):
        model_id = model.get("id") or ""
        if not model_id or not _is_chat_model(model_id):
            continue
        out.append(
            {
                "id": model_id,
                "label": model.get("name") or model_id,
                "vision": True,
                "desc": "",
            }
        )
    out.sort(key=lambda m: m["id"])
    return out


def test_key(provider, api_key, base_url=None):
    """Raise ApiError when the key does not work, else return the model count."""
    if not (api_key or "").strip():
        raise ApiError("Key is empty", kind="auth")
    return len(list_models(provider, api_key, base_url))


# --------------------------------------------------------------------------- #
# generation
# --------------------------------------------------------------------------- #

def _gemini_payload(system, history, user_text, image):
    parts = []
    if image:
        image_bytes, mime = image
        parts.append(
            {
                "inlineData": {
                    "mimeType": mime or "image/jpeg",
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            }
        )
    parts.append({"text": user_text})

    contents = []
    for role, text in history or []:
        contents.append(
            {
                "role": "model" if role in ("assistant", "model") else "user",
                "parts": [{"text": text}],
            }
        )
    contents.append({"role": "user", "parts": parts})

    payload = {
        "contents": contents,
        "generationConfig": {"temperature": 0.25, "maxOutputTokens": 4096},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    return payload


def _gemini_read(payload):
    candidates = payload.get("candidates") or []
    if not candidates:
        feedback = payload.get("promptFeedback") or {}
        reason = feedback.get("blockReason") or ""
        raise ApiError(reason or "no candidates", kind="blocked" if reason else "empty")
    candidate = candidates[0]
    content = candidate.get("content") or {}
    texts = []
    for part in content.get("parts") or []:
        if part.get("thought"):
            continue
        if isinstance(part.get("text"), str):
            texts.append(part["text"])
    text = "".join(texts).strip()
    if not text:
        reason = candidate.get("finishReason") or ""
        raise ApiError(reason or "empty response", kind="empty")
    return text


def _openai_payload(system, history, user_text, image):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    for role, text in history or []:
        messages.append(
            {
                "role": "assistant" if role in ("assistant", "model") else "user",
                "content": text,
            }
        )
    content = [{"type": "text", "text": user_text}]
    if image:
        image_bytes, mime = image
        encoded = base64.b64encode(image_bytes).decode("ascii")
        content.insert(
            0,
            {
                "type": "image_url",
                "image_url": {"url": "data:%s;base64,%s" % (mime or "image/jpeg", encoded)},
            },
        )
    messages.append({"role": "user", "content": content})
    return {"messages": messages, "temperature": 0.25, "max_tokens": 4096}


def _openai_read(payload):
    choices = payload.get("choices") or []
    if not choices:
        raise ApiError("no choices", kind="empty")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        text = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    else:
        text = content or ""
    text = text.strip()
    if not text:
        raise ApiError("empty response", kind="empty")
    return text


def generate(
    provider,
    api_key,
    model,
    system="",
    history=None,
    user_text="",
    image=None,
    base_url=None,
):
    """Return the model's reply text. ``image`` is ``(bytes, mime)`` or None."""
    provider = (provider or "gemini").lower()
    if not model:
        raise ApiError("no model selected", kind="model")

    if provider == "gemini":
        url = "%s/models/%s:generateContent?key=%s" % (
            GEMINI_BASE,
            urllib.parse.quote(model, safe=""),
            urllib.parse.quote(api_key or "", safe=""),
        )
        payload = _open(
            url, body=_gemini_payload(system, history, user_text, image)
        )
        return _gemini_read(payload)

    base = (base_url or OPENAI_DEFAULT_BASE).rstrip("/")
    payload = _open(
        base + "/chat/completions",
        body=_openai_payload(system, history, user_text, image),
        headers={"Authorization": "Bearer %s" % (api_key or "")},
    )
    return _openai_read(payload)
