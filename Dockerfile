FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ARENA_RESULTS_DIR=/app/results \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

WORKDIR /app

# dependencies + the arena package
COPY pyproject.toml ./
COPY src ./src
RUN pip install . streamlit fastapi uvicorn requests

COPY ui ./ui
COPY scripts ./scripts
COPY results ./results

# run as a normal user, not root
RUN useradd -m app && chown -R app /app
USER app

EXPOSE 8000 8501
CMD ["uvicorn", "arena.api:app", "--host", "0.0.0.0", "--port", "8000"]