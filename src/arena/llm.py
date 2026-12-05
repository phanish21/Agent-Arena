"""One place to create the chat model, so switching provider is a config change."""
from __future__ import annotations

import os
import warnings

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

warnings.filterwarnings("ignore", message=".*fixed sampling defaults.*")

def get_llm(temperature: float = 0.0):
    load_dotenv()
    model = os.environ.get("ARENA_MODEL")
    provider = os.environ.get("ARENA_PROVIDER", "google_genai")
    if not model:
        raise RuntimeError(
            "ARENA_MODEL is not set. Copy .env.example to .env and set a model name "
            "(e.g. a current Flash model from Google AI Studio)."
        )
    return init_chat_model(
        model,
        model_provider=provider,
        temperature=temperature,
        timeout=60,
        max_retries=1,
    )
