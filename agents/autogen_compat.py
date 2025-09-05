# agents/autogen_compat.py
"""
Compatibility shim for Microsoft AutoGen package layout changes.
Imports ConversableAgent (and friends) from whichever package is available.
"""

from __future__ import annotations

ConversableAgent = None  # type: ignore
# You can add more exports here as needed in your project:
# UserProxyAgent, AssistantAgent, GroupChat, GroupChatManager, etc.

# Try new package names first (0.10+)
try:
    # Variant A (common in newer builds)
    from autogen_agentchat.conversable_agent import ConversableAgent as _CA  # type: ignore
    ConversableAgent = _CA  # type: ignore
except Exception:
    try:
        # Variant B (sometimes bundled under 'autogen_agentchat.agents')
        from autogen_agentchat.agents import ConversableAgent as _CA  # type: ignore
        ConversableAgent = _CA  # type: ignore
    except Exception:
        try:
            # Legacy (0.2.x style)
            from autogen.agentchat.conversable_agent import ConversableAgent as _CA  # type: ignore
            ConversableAgent = _CA  # type: ignore
        except Exception:
            try:
                # Very old fallback
                from autogen import ConversableAgent as _CA  # type: ignore
                ConversableAgent = _CA  # type: ignore
            except Exception:
                ConversableAgent = None  # type: ignore
