# agents/table_agent.py
from __future__ import annotations
import json, re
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
    """Tiny shim that mimics the parts we use: generate_reply + register_reply (no-op)."""
    def __init__(self, name: str = "TableAgentShim", **kwargs: Any) -> None:
        self.name = name
        self.llm_config: Dict[str, Any] = kwargs.get("llm_config", {})
    def generate_reply(self, messages: List[Dict[str, Any]] | None = None, **_: Any):
        _, payload = reply_func(self, messages=messages)
        return {"content": payload.get("content", "{}")}
    def register_reply(self, *_, **__):
        return None

# -----------------------------------------------------------------------------
# Simple reply_func
# Expects last message like:
#   {"role":"user","content":"...", "table_hints":["Qty","Price","Total"]}  (optional key)
# Returns a JSON with naive row extraction (falls back if no LLM).
# -----------------------------------------------------------------------------
def reply_func(recipient, messages=None, sender=None, config=None):
    msg = (messages or [{}])[-1]
    text: str = msg.get("content") or msg.get("text") or ""
    hints: List[str] = msg.get("table_hints") or []

    if not isinstance(text, str) or not text.strip():
        return True, {
            "name": getattr(recipient, "name", "TableAgent"),
            "role": "assistant",
            "summary": {},
            "content": json.dumps({"error": "Missing table text"})
        }

    # If a real llm_client is provided (some AutoGen builds), try that first
    llm_client = None
    try:
        llm_client = recipient.llm_config.get("llm_client") if hasattr(recipient, "llm_config") else None
    except Exception:
        llm_client = None

    if llm_client:
        try:
            config_list = recipient.llm_config.get("config_list", [{}])
            model = config_list[0].get("model", "gpt-4o-mini")
            prompt = (
                "Extract line items from the text below. "
                "Return ONLY JSON in this form: "
                '{"columns":["ColA","ColB",...],"rows":[["r1c1","r1c2",...], ...]}\n\n'
                f"Hints (optional): {hints}\n\nTEXT:\n{text}"
            )
            rsp = llm_client.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
            )
            content = rsp.choices[0].message.content.strip()
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError:
                parsed = {"columns": [], "rows": []}
                content = json.dumps({"error": "Invalid JSON from LLM", "raw": content})
            return True, {
                "name": getattr(recipient, "name", "TableAgent"),
                "role": "assistant",
                "summary": parsed,
                "content": json.dumps(parsed),
            }
        except Exception:
            # fall through to heuristic
            pass

    # ---------------- Heuristic fallback ----------------
    # Detect columns by scanning first lines that contain multiple tokens separated by 2+ spaces or tabs.
    lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]
    sep = re.compile(r"\s{2,}|\t+")

    columns: List[str] = []
    rows: List[List[str]] = []
    # Try to infer header
    if lines:
        header_candidates = [ln for ln in lines[:10] if len(sep.split(ln)) >= 2]
        if header_candidates:
            first = header_candidates[0]
            columns = [c.strip() for c in sep.split(first) if c.strip()]
            start_idx = lines.index(first) + 1
            for ln in lines[start_idx:]:
                parts = [c.strip() for c in sep.split(ln)]
                if len(parts) >= max(2, len(columns) or 2):
                    rows.append(parts)
        else:
            # fallback: treat each line as a single-cell row
            columns = hints or ["Line"]
            rows = [[ln] for ln in lines]

    parsed = {"columns": columns, "rows": rows}
    return True, {
        "name": getattr(recipient, "name", "TableAgent"),
        "role": "assistant",
        "summary": parsed,
        "content": json.dumps(parsed),
    }

# -----------------------------------------------------------------------------
# Factory
# -----------------------------------------------------------------------------
def create_table_agent(**kwargs: Any):
    if _AUTOGEN_CA is not None:
        try:
            agent = _AUTOGEN_CA(name="TableAgent", human_input_mode="NEVER", **kwargs)
        except TypeError:
            agent = _AUTOGEN_CA(name="TableAgent", human_input_mode="NEVER")
        try:
            agent.register_reply(trigger=lambda *_: True, reply_func=reply_func)
        except Exception:
            pass
        return agent

    agent = _ShimConversableAgent(name="TableAgentShim", **kwargs)
    try:
        agent.register_reply(trigger=lambda *_: True, reply_func=reply_func)
    except Exception:
        pass
    return agent
