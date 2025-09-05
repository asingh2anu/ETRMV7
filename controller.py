import json
from typing import Dict, Any, Optional
from agents.text_agent import create_text_agent
from agents.table_agent import create_table_agent
from agents.image_agent import create_image_agent
from utils.pdf_utils import extract_text_from_pdf, has_table, has_images



def _merge(*outs) -> Dict[str, Dict]:
    merged: Dict[str, Dict] = {}
    for out in outs:
        if not out or not isinstance(out, dict):
            print("[DEBUG] Skipping invalid or empty output during merge.")
            continue
        fields = out.get("fields", {})
        if not isinstance(fields, dict):
            print("[DEBUG] Skipping output with malformed 'fields' dict.")
            continue
        for k, v in fields.items():
            if v and (
                k not in merged
                or out.get("confidence", 0) > merged[k].get("Confidence", 0)
            ):
                merged[k] = {
                    "Value": v,
                    "Agent": out.get("agent"),
                    "Confidence": out.get("confidence", 0),
                }
    return merged


def _safe_json_loads(content: Any, label: str = "") -> Optional[dict]:
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            print(f"[ERROR] JSON decoding failed for {label}: {e}")
            print(f"[DEBUG] Raw content: {content}")
            return None
    elif isinstance(content, dict):
        return content
    print(f"[DEBUG] Unexpected content type in {label}: {type(content)}")
    return None


def run_pipeline(pdf_path: str):
    outputs = []
    print(f"[INFO] Starting extraction pipeline for file: {pdf_path}")

    # 1️⃣ TextAgent
    try:
        print("[INFO] Running TextAgent...")
        txt_agent = create_text_agent()
        raw_text = extract_text_from_pdf(pdf_path)  # ✅ FIXED FUNCTION
        txt_reply = txt_agent.generate_reply(
            messages=[{"role": "user", "content": raw_text}]
        )
        txt_data = _safe_json_loads(txt_reply, label="TextAgent")
        if txt_data:
            outputs.append(txt_data)
        else:
            print("[WARN] TextAgent returned no usable data.")
    except Exception as e:
        print(f"[ERROR] TextAgent failed: {e}")


    # 2️⃣ TableAgent
    if has_table(pdf_path):
        try:
            print("[INFO] Running TableAgent...")
            tbl_agent = create_table_agent()
            tbl_reply = tbl_agent.generate_reply(
                messages=[{"role": "user", "content": pdf_path}]
            )
            tbl_data = _safe_json_loads(tbl_reply, label="TableAgent")  # FIXED
            if tbl_data:
                outputs.append(tbl_data)
            else:
                print("[WARN] TableAgent returned no usable data.")
        except Exception as e:
            print(f"[ERROR] TableAgent failed: {e}")
    else:
        print("[INFO] No tables found, skipping TableAgent.")

    # 3️⃣ ImageAgent
    if has_images(pdf_path):
        try:
            print("[INFO] Running ImageAgent...")
            img_agent = create_image_agent()
            img_reply = img_agent.generate_reply(
                messages=[{"role": "user", "content": pdf_path}]
            )
            img_data = _safe_json_loads(img_reply, label="ImageAgent")  # FIXED
            if img_data:
                outputs.append(img_data)
            else:
                print("[WARN] ImageAgent returned no usable data.")
        except Exception as e:
            print(f"[ERROR] ImageAgent failed: {e}")
    else:
        print("[INFO] No images found, skipping ImageAgent.")

    # 🔁 Merge all results
    merged = _merge(*outputs)
    print(f"[INFO] Extraction complete. Fields extracted: {list(merged.keys())}")

    return {
        "extracted_data": [
            {"Field": k, **v} for k, v in sorted(merged.items())
        ],
        "cleaned_data": merged,
    }

