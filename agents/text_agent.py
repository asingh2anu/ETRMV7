# agents/text_agent.py
from __future__ import annotations
import os, json, re
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv

load_dotenv()

# -----------------------------------------------------------------------------
# Robust AutoGen import (no hard fail) + shim
# -----------------------------------------------------------------------------
_AUTOGEN_CA = None  # runtime handle to ConversableAgent, if importable
try:
    # Newer AutoGen
    from autogen.agentchat.conversable_agent import ConversableAgent as _CA  # type: ignore[reportMissingImports]
    _AUTOGEN_CA = _CA
except Exception:
    try:
        # Legacy path
        from autogen.agentchat import ConversableAgent as _CA  # type: ignore[reportMissingImports]
        _AUTOGEN_CA = _CA
    except Exception:
        try:
            # Some forks
            from autogen_core import ConversableAgent as _CA  # type: ignore[reportMissingImports]
            _AUTOGEN_CA = _CA
        except Exception:
            _AUTOGEN_CA = None  # not available

class _ShimConversableAgent:
    """Mimics the tiny bit of API we use: generate_reply + register_reply (no-op)."""
    def __init__(self, name: str = "TextAgentShim", **kwargs: Any) -> None:
        self.name = name
        self.llm_config: Dict[str, Any] = kwargs.get("llm_config", {})
    def generate_reply(self, messages: List[Dict[str, Any]] | None = None, **_: Any):
        payload = reply_func(self, messages=messages)[1]
        return {"content": payload.get("content", "{}")}
    def register_reply(self, *_, **__):
        return None

# -----------------------------------------------------------------------------
# Env config
# -----------------------------------------------------------------------------
USE_OLLAMA: bool = os.getenv("USE_OLLAMA", "false").lower() == "true"
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3")
OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "NULL")
OPENAI_API_BASE: Optional[str] = os.getenv("OPENAI_API_BASE")  # e.g., http://localhost:11434/v1

# -----------------------------------------------------------------------------
# Core reply function (works for real agent & shim)
# expects last message: {"text": "...", "fields": [...]}
# -----------------------------------------------------------------------------
def reply_func(recipient, messages=None, sender=None, config=None):
    msg = (messages or [{}])[-1]
    text: str = msg.get("text") or msg.get("content") or ""
    fields: List[str] = msg.get("fields") or []

    if not isinstance(text, str) or not text.strip() or not fields:
        return True, {
            "name": getattr(recipient, "name", "TextAgent"),
            "role": "assistant",
            "summary": {},
            "content": json.dumps({"error": "Missing text or fields"})
        }

    # Try LLM client if present (some AutoGen builds fill this)
    llm_client = None
    try:
        llm_client = recipient.llm_config.get("llm_client") if hasattr(recipient, "llm_config") else None
    except Exception:
        llm_client = None

    if llm_client:
        try:
            config_list = recipient.llm_config.get("config_list", [{}])
            model = config_list[0].get("model", OPENAI_MODEL)
            prompt = (
                "You are an intelligent invoice parser. Extract the following fields from the text:\n"
                f"Fields: {fields}\n\nText:\n{text}\n\n"
                "Return ONLY a compact JSON object like:\n"
                '{ "field1": {"value":"...", "score":0.95}, "field2": {"value":"...", "score":0.88} }'
            )
            rsp = llm_client.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
            )
            content = rsp.choices[0].message.content.strip()
            try:
                extracted = json.loads(content)
            except json.JSONDecodeError:
                extracted = {}
                content = json.dumps({"error": "Invalid JSON returned by LLM", "raw": content})
            return True, {
                "name": getattr(recipient, "name", "TextAgent"),
                "role": "assistant",
                "summary": extracted,
                "content": content
            }
        except Exception:
            # fall back to heuristic below
            pass

    # ---- Heuristic fallback (regexy) ----
    extracted: Dict[str, Dict[str, Any]] = {}
    lower_text = text.lower()
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]

    def find_value_for(field: str) -> str:
        pat = re.compile(rf"\b{re.escape(field)}\s*[:\-]\s*(.+)", re.I)
        for ln in lines:
            m = pat.search(ln)
            if m:
                return m.group(1).strip()
        for ln in lines:
            if field.lower() in ln.lower():
                parts = re.split(r"[:\-]\s*", ln, maxsplit=1)
                if len(parts) == 2:
                    return parts[1].strip()
        if "date" in field.lower():
            m = re.search(r"\b(?:\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\b", lower_text)
            if m:
                return m.group(0)
        if any(k in field.lower() for k in ["amount", "total"]):
            m = re.search(r"\b(?:usd\s*)?\$?\s*\d{1,3}(?:[,\s]\d{3})*(?:\.\d+)?\b", lower_text)
            if m:
                return m.group(0)
        return ""

    for f in fields:
        val = find_value_for(str(f))
        extracted[str(f)] = {"value": val, "score": 0.65 if val else 0.0}

    return True, {
        "name": getattr(recipient, "name", "TextAgent"),
        "role": "assistant",
        "summary": extracted,
        "content": json.dumps(extracted)
    }

# -----------------------------------------------------------------------------
# Factory
# -----------------------------------------------------------------------------
def create_text_agent() -> Any:
    # IMPORTANT: llm_config must be a dict (Pylance error came from assigning True)
    if USE_OLLAMA:
        llm_config: Dict[str, Any] = {
            "config_list": [{
                "model": OLLAMA_MODEL,
                "base_url": OPENAI_API_BASE or "http://localhost:11434/v1",
                "api_key": os.getenv("OLLAMA_API_KEY", "NULL"),
            }],
            "llm_client": None,  # some AutoGen builds create client automatically
        }
    else:
        llm_config = {
            "config_list": [{
                "model": OPENAI_MODEL,
                "base_url": OPENAI_API_BASE,  # None allowed; SDK may default
                "api_key": os.getenv("OPENAI_API_KEY", ""),
            }],
            "llm_client": None,
        }

    if _AUTOGEN_CA is not None:
        try:
            agent = _AUTOGEN_CA(name="TextAgent", human_input_mode="NEVER", llm_config=llm_config)
        except TypeError:
            agent = _AUTOGEN_CA(name="TextAgent", human_input_mode="NEVER")
            # attach config for our reply_func to read
            setattr(agent, "llm_config", llm_config)
        try:
            agent.register_reply(trigger=lambda *_: True, reply_func=reply_func)
        except Exception:
            pass
        return agent

    # Fallback shim (no AutoGen)
    agent = _ShimConversableAgent(name="TextAgentShim", llm_config=llm_config)
    try:
        agent.register_reply(trigger=lambda *_: True, reply_func=reply_func)
    except Exception:
        pass
    return agent
