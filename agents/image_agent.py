# agents/image_agent.py
from __future__ import annotations
import json
from typing import Any, Dict, List, Optional

# -----------------------------------------------------------------------------
# Robust AutoGen import (multi-path) + shim fallback
# -----------------------------------------------------------------------------
_AUTOGEN_CA = None  # runtime handle to ConversableAgent, if available
try:
    from autogen.agentchat.conversable_agent import ConversableAgent as _CA  # type: ignore
    _AUTOGEN_CA = _CA
except Exception:
    try:
        from autogen.agentchat import ConversableAgent as _CA  # type: ignore
        _AUTOGEN_CA = _CA
    except Exception:
        try:
            from autogen_core import ConversableAgent as _CA  # type: ignore
            _AUTOGEN_CA = _CA
        except Exception:
            _AUTOGEN_CA = None  # not available

class _ShimConversableAgent:
    """Tiny shim: implements generate_reply + register_reply (no-op)."""
    def __init__(self, name: str = "ImageAgentShim", **kwargs: Any) -> None:
        self.name = name
        self.llm_config: Dict[str, Any] = kwargs.get("llm_config", {})
    def generate_reply(self, messages: List[Dict[str, Any]] | None = None, **_: Any):
        payload = reply_func(self, messages=messages)[1]
        return {"content": payload.get("content", "{}")}
    def register_reply(self, *_, **__):
        return None

# -----------------------------------------------------------------------------
# reply_func
# Expects last message like:
#   {
#     "role":"user",
#     "content":"Describe the image" or "Extract data",
#     "image_urls": ["http://...", ...]  # optional, ignored in shim
#   }
# Returns JSON: {"result":"...", "note":"..."}
# -----------------------------------------------------------------------------
def reply_func(recipient, messages=None, sender=None, config=None):
    msg = (messages or [{}])[-1]
    text: str = msg.get("content") or msg.get("text") or ""
    image_urls: List[str] = msg.get("image_urls") or []

    if not isinstance(text, str) or not text.strip():
        return True, {
            "name": getattr(recipient, "name", "ImageAgent"),
            "role": "assistant",
            "summary": {},
            "content": json.dumps({"error": "Missing instructions"})
        }

    # If a real llm_client exists, some implementations could do VLM calls here.
    # Since environments vary, we keep a safe echo response by default.
    result = {
        "result": f"Image task received: {text}",
        "images": image_urls,
        "note": "AutoGen not available or VLM not configured; returning stub response"
    }

    return True, {
        "name": getattr(recipient, "name", "ImageAgent"),
        "role": "assistant",
        "summary": result,
        "content": json.dumps(result)
    }

# -----------------------------------------------------------------------------
# Factory
# -----------------------------------------------------------------------------
def create_image_agent(**kwargs: Any):
    if _AUTOGEN_CA is not None:
        try:
            agent = _AUTOGEN_CA(name="ImageAgent", human_input_mode="NEVER", **kwargs)
        except TypeError:
            agent = _AUTOGEN_CA(name="ImageAgent", human_input_mode="NEVER")
        try:
            agent.register_reply(trigger=lambda *_: True, reply_func=reply_func)
        except Exception:
            pass
        return agent

    agent = _ShimConversableAgent(name="ImageAgentShim", **kwargs)
    try:
        agent.register_reply(trigger=lambda *_: True, reply_func=reply_func)
    except Exception:
        pass
    return agent
