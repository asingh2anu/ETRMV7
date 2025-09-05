import os
import io
import psycopg2
import pandas as pd
from openpyxl import Workbook
from fastapi.responses import StreamingResponse
try:
    from config.db_config import DB_CONFIG
except (ImportError, ModuleNotFoundError, AttributeError):
    # Fallback or mock configuration for DB_CONFIG if import fails
    DB_CONFIG = {
        "database": "etrm_db",
        "user": "postgres",
        "password": "Skyanu3009@",
        "host": "localhost",
        "port": "5432"
    }

def export_run_to_excel(run_id: str):
    dsn = (
        f"dbname='{DB_CONFIG['database']}' "
        f"user='{DB_CONFIG['user']}' "
        f"password='{DB_CONFIG['password']}' "
        f"host='{DB_CONFIG['host']}' "
        f"port='{DB_CONFIG['port']}'"
    )

    conn = psycopg2.connect(dsn)
    cur = conn.cursor()

    query = """
    SELECT e.field_name, e.extracted_value,
           v.expected_value, v.validation_status,
           a.corrected_value, a.confidence, a.note
    FROM extraction_results e
    LEFT JOIN validation_results v ON e.run_id = v.run_id AND e.field_name = v.field_name
    LEFT JOIN autocorrection_results a ON e.run_id = a.run_id AND e.field_name = a.field_name
    WHERE e.run_id = %s;
    """
    cur.execute(query, (run_id,))
    rows = cur.fetchall()
    cur.close()
    conn.close()

    # Build DataFrame
    df = pd.DataFrame(rows, columns=[
        "Field Name", "Extracted Value", "Expected Value",
        "Validation Status", "Corrected Value", "Confidence", "Note"
    ])

    # Write to Excel in-memory
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Validation Results")
    output.seek(0)

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=validation_{run_id}.xlsx"}
    )
