import os

USE_OLLAMA = os.getenv("USE_OLLAMA", "false").lower() == "true"

if USE_OLLAMA:
    llm_config = {
        "model": "llama3",
        "base_url": "http://localhost:11434",
        "api_key": "ollama",
        "timeout": 60,
    }
else:
    llm_config = {
        "model": os.getenv("OPENAI_MODEL", "gpt-4"),
        "api_key": os.getenv("OPENAI_API_KEY"),
        "timeout": 60,
    }
