import datetime
import json
from typing import Dict, Any, List


class RCAAgent:
    def __init__(self, storage_path: str = "rca_logs.json"):
        self.logs = []
        self.storage_path = storage_path

    def log(self, stage: str, reason: str, details: dict):
        self.logs.append({
            "stage": stage,
            "reason": reason,
            "details": details
        })

    def get_logs(self, last_n: int = 50):
        return self.logs[-last_n:]

    def _load_existing_logs(self):
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                self.logs = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            self.logs = []

    def _save_logs(self):
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(self.logs, f, default=str, indent=2)

    def run(
        self,
        template_result: Dict[str, Any],
        field_result: Dict[str, Any],
        extraction_result: Dict[str, Any],
        validation_result: Dict[str, Any],
        auto_correction_result: Dict[str, Any],
        feedback_result: Dict[str, Any]
    ) -> Dict[str, Any]:

        failure_type = None
        details = ""
        suggested_fix = ""

        # --- RCA Rules ---
        if template_result.get("status") == "mismatch":
            failure_type = "Template Mismatch"
            details = f"Expected '{template_result.get('expected')}', got '{template_result.get('detected')}'"
            suggested_fix = "Review template detection rules."

        elif field_result.get("missing_fields"):
            failure_type = "Field Missing"
            details = f"Missing: {field_result['missing_fields']}"
            suggested_fix = "Enhance FieldAgent extraction logic."

        elif extraction_result.get("status") == "failure":
            failure_type = "Extraction Failure"
            details = extraction_result.get("error", "Source data missing or unclear.")
            suggested_fix = "Improve OCR/table/image parsing."

        elif validation_result.get("status") == "failed":
            failure_type = "Validation Failure"
            details = validation_result.get("errors", "Key field validation failed.")
            suggested_fix = "Adjust ValidationAgent rules."

        elif auto_correction_result.get("status") == "incorrect":
            failure_type = "Auto Correction Error"
            details = auto_correction_result.get("error", "Incorrect correction detected.")
            suggested_fix = "Improve AutoCorrection model."

        elif not feedback_result.get("feedback_data"):
            failure_type = "Feedback Missing"
            details = "No user feedback available."
            suggested_fix = "Ensure feedback UI sends data."

        else:
            failure_type = "Unknown Failure"
            details = "No clear cause detected."
            suggested_fix = "Manual investigation required."

        result = {
            "timestamp": datetime.datetime.utcnow().isoformat(),
            "failure_type": failure_type,
            "details": details,
            "suggested_fix": suggested_fix
        }

        # Store locally in memory and file
        self.logs.append(result)
        self._save_logs()

        return result
