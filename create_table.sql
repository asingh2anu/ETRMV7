-- Core results table
CREATE TABLE IF NOT EXISTS pdf_extraction_results (
    id SERIAL PRIMARY KEY,
    filename TEXT,
    template_type TEXT,
    quality_score FLOAT,
    selected_fields JSONB,
    matched_fields JSONB,
    extraction_results JSONB,
    created_at TIMESTAMP DEFAULT now()
);

-- Feedback storage
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS feedback_schema (
    id SERIAL PRIMARY KEY,
    template_type TEXT,
    field_name TEXT,
    extracted_value TEXT,
    feedback_text TEXT,
    category TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS feedback_kb (
    id SERIAL PRIMARY KEY,
    template_type TEXT,
    field_name TEXT,
    feedback_text TEXT,
    category TEXT,
    embedding VECTOR(384),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
