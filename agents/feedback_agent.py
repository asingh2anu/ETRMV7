# agents/feedback_agent.py
from __future__ import annotations

"""
FeedbackAgent:
- Persists user corrections to Chroma (feedback_kb + feedback_schema).
- Optionally asks a local Ollama LLM for improvement suggestions.
- Applies feedback to extracted results (list-rows or dict key->val).
"""

from typing import Dict, Any, List, Optional, Tuple
import copy
import requests

# --- Chroma persistence helpers ------------------------------------------------
from utils.chroma_store import add_feedback_kb, upsert_feedback_schema


def record_user_feedback(
    doc_id: str,
    field: str,
    wrong_value: str,
    correct_value: str,
    reason: Optional[str] = None,
) -> None:
    """
    Save a correction to the vector KB and a simple mapping rule.
    """
    # Vector KB example (used by AutoCorrectionAgent.suggest_correction)
    add_feedback_kb(
        field=field,
        wrong_value=wrong_value or "",
        correct_value=correct_value or "",
        meta={"doc_id": doc_id, "reason": reason or ""},
    )

    # Optional structured rule (exact mapping) for deterministic lookups
    rule_key = f"{field}::map::{wrong_value}"
    upsert_feedback_schema(
        rule_key=rule_key,
        content=correct_value or "",
        meta={"field": field, "type": "mapping"},
    )


# --- Main agent ----------------------------------------------------------------
class FeedbackAgent:
    def __init__(self, model_name: str = "llama3", ollama_url: str = "http://localhost:11434"):
        """
        If Ollama isn't running, calls to ask_ollama() will just return an error string.
        """
        self.model_name = model_name
        self.ollama_url = ollama_url

    # ---------------- LLM helper ----------------
    def ask_ollama(self, prompt: str) -> str:
        """
        Send a prompt to the local Ollama model and get the generated response.
        """
        try:
            resp = requests.post(
                f"{self.ollama_url}/api/generate",
                json={"model": self.model_name, "prompt": prompt, "stream": False},
                timeout=60,
            )
            resp.raise_for_status()
            data = resp.json()
            return (data.get("response") or "").strip()
        except Exception as e:
            return f"[FeedbackAgent Error] {str(e)}"

    def process_feedback_with_llm(self, extraction_results: Any, user_feedback: Any) -> str:
        """
        Use the LLM to suggest improvements in a human-readable, structured way.
        """
        prompt = f"""
You are a document extraction QA assistant.

Here are the extracted results:
{extraction_results}

User feedback:
{user_feedback}

Please propose improvements in a structured JSON-like outline:
- fields_to_change: [{{"field": "...", "correct_value": "...", "reason": "..."}}]
- notes: "..."
Keep it concise and focused on specific, actionable changes.
"""
        return self.ask_ollama(prompt)

    # ------------- Apply & Persist feedback -------------
    def apply_and_persist_feedback(
        self,
        doc_id: str,
        extracted: Any,
        feedback_items: List[Dict[str, str]],
        persist: bool = True,
    ) -> Tuple[Any, List[Dict[str, str]]]:
        """
        Apply user feedback to extracted results and optionally persist each correction.

        Parameters
        ----------
        doc_id : str
            PDF file name or unique id.
        extracted : Any
            Either:
              - list of rows like [{"Field": "...", "Value": "...", ...}, ...]
              - or dict like {"FieldName": "Value", ...}
        feedback_items : List[Dict[str, str]]
            Each item can contain:
              { "field": str, "correct_value": str, "reason": Optional[str] }
            'wrong_value' is optional; we'll infer from 'extracted'.
        persist : bool
            If True, call record_user_feedback(...) for each change.

        Returns
        -------
        (updated_extracted, applied_changes)
        """
        updated = copy.deepcopy(extracted)
        flat = self._as_flat_map(updated)  # field -> value
        applied: List[Dict[str, str]] = []

        for fb in feedback_items or []:
            field = (fb.get("field") or "").strip()
            correct_value = (fb.get("correct_value") or "").strip()
            reason = (fb.get("reason") or "").strip()

            if not field:
                continue

            wrong_value = flat.get(field, "")  # infer if not provided
            # Update in-memory structures
            self._update_in_place(updated, field, correct_value)

            # Persist to Chroma stores
            if persist:
                try:
                    record_user_feedback(doc_id, field, wrong_value, correct_value, reason or None)
                except Exception as e:
                    # Do not break the flow because of persistence errors
                    applied.append({
                        "field": field,
                        "wrong_value": wrong_value,
                        "correct_value": correct_value,
                        "reason": reason,
                        "persist_error": str(e),
                    })
                    continue

            applied.append({
                "field": field,
                "wrong_value": wrong_value,
                "correct_value": correct_value,
                "reason": reason,
            })
            # Update flat cache as well
            flat[field] = correct_value

        return updated, applied

    # ---------------- utils ----------------
    @staticmethod
    def _as_flat_map(extracted: Any) -> Dict[str, str]:
        """
        Convert supported extracted formats to a flat {field: value} map.
        """
        if isinstance(extracted, dict):
            # dict of field->value OR {"extracted_data": {...}}
            if "extracted_data" in extracted and isinstance(extracted["extracted_data"], dict):
                return {str(k): str(v) for k, v in extracted["extracted_data"].items()}
            return {str(k): str(v) for k, v in extracted.items()}

        flat: Dict[str, str] = {}
        if isinstance(extracted, list):
            # list of rows [{"Field": "...", "Value": "..."}]
            for row in extracted:
                if isinstance(row, dict) and "Field" in row and "Value" in row:
                    flat[str(row["Field"])] = str(row["Value"])
        return flat

    @staticmethod
    def _update_in_place(extracted: Any, field: str, new_value: str) -> None:
        """
        Mutate extracted results in place with the new value.
        Supports both list-rows and dict forms.
        """
        if isinstance(extracted, dict):
            if "extracted_data" in extracted and isinstance(extracted["extracted_data"], dict):
                extracted["extracted_data"][field] = new_value
            else:
                extracted[field] = new_value
            return

        if isinstance(extracted, list):
            for row in extracted:
                if isinstance(row, dict) and row.get("Field") == field:
                    row["Value"] = new_value
                    # keep optional columns in sync if present
                    if "AbbreviationExpanded" in row:
                        row["AbbreviationExpanded"] = new_value
                    if "ValidationStatus" in row:
                        row["ValidationStatus"] = "Valid" if new_value and new_value != "N/A" else "Invalid"
                    break
