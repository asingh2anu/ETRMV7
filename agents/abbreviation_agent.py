# pyright: reportMissingImports=false, reportAttributeAccessIssue=false
"""
AbbreviationAgent
-----------------
AutoGen-compatible agent that expands a term into WordNet synonyms and an
optional local-LLM explanation via Ollama. Includes a robust AutoGen shim.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Callable, Tuple

# ----- logging (quiet by default; set to DEBUG locally) -----
logger = logging.getLogger(__name__)
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter("[%(levelname)s] %(name)s: %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

# ============================================================
# AutoGen import shim (multi-path, no hard failure)
# ============================================================
_AUTOGEN_CA = None  # runtime handle to ConversableAgent, if available
_HAS_AUTOGEN = False

for path in (
    "autogen.agentchat.conversable_agent",  # v0.2+
    "autogen.agentchat",                    # some builds
    "autogen",                              # legacy top-level
):
    try:
        if path == "autogen.agentchat.conversable_agent":
            from autogen.agentchat.conversable_agent import ConversableAgent as _CA  # type: ignore
        elif path == "autogen.agentchat":
            from autogen.agentchat import ConversableAgent as _CA  # type: ignore
        else:
            from autogen import ConversableAgent as _CA  # type: ignore[attr-defined]
        _AUTOGEN_CA = _CA
        _HAS_AUTOGEN = True
        break
    except Exception:
        continue

class _ShimConversableAgent:
    """Tiny shim: implements generate_reply + register_reply (no-op trigger)."""
    def __init__(self, name: str, human_input_mode: Optional[str] = None, **kwargs: Any) -> None:
        self.name = name
        self.human_input_mode = human_input_mode
        self._reply_func: Optional[Callable[..., Tuple[bool, Dict[str, Any]]]] = None

    # Keep signature permissive to match different AutoGen versions
    def register_reply(self, trigger: Any = None, reply_func: Optional[Callable[..., Tuple[bool, Dict[str, Any]]]] = None, **_: Any):
        # Store only the function; our generate_reply ignores trigger and calls it directly
        if callable(reply_func):
            self._reply_func = reply_func

    def generate_reply(self, messages: List[Dict[str, Any]] | None = None, **_: Any):
        if self._reply_func:
            result = self._reply_func(self, messages=messages or [])
            # Ensure result is a tuple and second value is a dict
            if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
                msg = result[1]
                return {"content": msg.get("content", "{}")}
            return {"content": json.dumps({"note": "Invalid reply_func return value"})}
        return {"content": json.dumps({"note": "No reply_func registered"})}

# Always expose a symbol named ConversableAgent
ConversableAgent = _AUTOGEN_CA or _ShimConversableAgent  # type: ignore[assignment]
HAS_AUTOGEN = _HAS_AUTOGEN

if not HAS_AUTOGEN:
    # Info (not warning) to avoid scaring users; only logs once because of handler guard above
    logger.info("AutoGen not found; using built-in ConversableAgent shim.")

# ============================================================
# Optional Ollama import
# ============================================================
try:
    import ollama  # type: ignore
    _HAS_OLLAMA = True
except Exception:
    ollama = None  # type: ignore
    _HAS_OLLAMA = False

# ============================================================
# NLTK / WordNet (lazy, quiet)
# ============================================================
import nltk
from nltk.corpus import wordnet as wn

_wordnet_ready = False
def _ensure_wordnet() -> None:
    """Lazy probe + download (quiet) only once."""
    global _wordnet_ready
    if _wordnet_ready:
        return
    try:
        _ = wn.synsets("test")
        _wordnet_ready = True
        return
    except LookupError:
        pass
    try:
        nltk.download("wordnet", quiet=True)
        nltk.download("omw-1.4", quiet=True)
        _ = wn.synsets("test")
        _wordnet_ready = True
    except Exception as e:
        # Keep this at DEBUG so missing WordNet doesn't look like an error path
        logger.debug("WordNet unavailable: %s", e)
        _wordnet_ready = False

# ============================================================
# Synonym lookup (WordNet)
# ============================================================
def synonyms(term: str) -> List[str]:
    """Return unique WordNet synonyms for a given term (case-insensitive)."""
    if not term or not term.strip():
        return []
    _ensure_wordnet()
    if not _wordnet_ready:
        return []
    term_lower = term.lower().strip()
    syns = {
        lemma.name().replace("_", " ").strip()
        for syn in wn.synsets(term_lower) if syn is not None
        for lemma in syn.lemmas() if lemma and lemma.name().strip()
        if lemma.name().lower() != term_lower
    }
    out = sorted(syns)
    return out[:20]  # cap to 20 to keep payload small

# ============================================================
# Local LLM expansion via Ollama (optional)
# ============================================================
def llm_expand(term: str, model: str = "llama3") -> str:
    """Use local Ollama to explain a term and suggest synonyms (best-effort)."""
    if not term or not term.strip():
        return "No term provided."
    if not _HAS_OLLAMA or ollama is None:
        return "Ollama not available; skipping local-LLM expansion."
    prompt = (
        f"Explain the term '{term.strip()}' in 2-3 lines and list 6-10 plain-english synonyms.\n"
        "Format as: Explanation: ...\nSynonyms: a, b, c"
    )
    try:
        resp = ollama.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            options={"timeout": 20_000},  # may be ignored depending on build
        )
        return resp.get("message", {}).get("content", "(No content returned by Ollama)")
    except Exception as e:
        logger.debug("Ollama chat failed", exc_info=True)
        return f"Ollama not available or failed: {e}"

# ============================================================
# AutoGen reply function
# ============================================================
def _extract_latest_user_content(messages: List[Dict[str, Any]] | None) -> str:
    if not messages:
        return ""
    # newest at end; accept 'term', 'content', or 'text'
    for msg in reversed(messages):
        for key in ("term", "content", "text"):
            val = msg.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""

def reply_func(recipient: Any, messages: List[Dict[str, Any]] | None = None, **_: Any):
    """Return (is_termination, message_dict)."""
    term = _extract_latest_user_content(messages)
    payload: Dict[str, Any] = {
        "term": term,
        "local_synonyms": synonyms(term),
        "llm_expansion": llm_expand(term),
    }
    message = {
        "name": getattr(recipient, "name", "AbbreviationAgent"),
        "role": "assistant",
        "content": json.dumps(payload, ensure_ascii=False),
    }
    # Return False to keep conversation open (matches your current pipeline)
    return False, message

# ============================================================
# Factory
# ============================================================
def create_abbreviation_agent(**kwargs: Any):
    """Create and return the AbbreviationAgent (AutoGen or shim)."""
    agent = ConversableAgent(name="AbbreviationAgent", human_input_mode="NEVER", **kwargs)  # type: ignore[call-arg]
    # Always reply when asked
    try:
        agent.register_reply(trigger=lambda *_, **__: True, reply_func=reply_func)
    except Exception:
        # Some shims may ignore register_reply; that’s fine
        pass
    return agent

# ============================================================
# Local quick test (optional)
# ============================================================
if __name__ == "__main__":  # pragma: no cover
    logging.getLogger(__name__).setLevel(logging.DEBUG)
    a = create_abbreviation_agent()
    _, msg = reply_func(a, messages=[{"role": "user", "content": "invoice"}])
    print(json.loads(msg["content"]))
