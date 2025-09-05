# # rca_dashboard.py
# import streamlit as st
# import pandas as pd
# from utils.db import pg_query


# st.set_page_config(page_title="ETRM RCA Dashboard", layout="wide")

# st.title("🔎 RCA Failure Analytics Dashboard")

# # Filters
# run_id = st.text_input("Run ID (leave blank for all)", "")
# pdf_id = st.text_input("PDF ID (leave blank for all)", "")

# query = """
#     SELECT run_id, pdf_id, agent, code, meta_json::text as details, created_at
#     FROM rca_logs
#     WHERE (%s = '' OR run_id = %s)
#       AND (%s = '' OR pdf_id = %s)
#     ORDER BY created_at DESC
#     LIMIT 200
# """
# rows = pg_query(query, (run_id, run_id, pdf_id, pdf_id), fetch=True)

# if rows:
#     df = pd.DataFrame(rows)
#     st.dataframe(df, use_container_width=True)

#     # Aggregate counts
#     agg_query = """
#         SELECT agent, code, COUNT(*) as count
#         FROM rca_logs
#         WHERE (%s = '' OR run_id = %s)
#           AND (%s = '' OR pdf_id = %s)
#         GROUP BY agent, code
#         ORDER BY count DESC
#     """
#     agg_rows = pg_query(agg_query, (run_id, run_id, pdf_id, pdf_id), fetch=True)
#     agg_df = pd.DataFrame(agg_rows)

#     st.subheader("📊 Failure Counts by Agent & Code")
#     st.bar_chart(agg_df.set_index("code")["count"])
# else:
#     st.warning("No RCA logs found for given filters.")
