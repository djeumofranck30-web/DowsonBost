# Backend image: API, analysis worker and scheduler (see docker-compose.yml).
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATABASE_POOL_MODE=session

WORKDIR /app

# LaTeX draws the CVs and the cover letters (latex_engine.py).
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        lmodern \
        texlive-latex-base \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["python", "scripts/run_api.py"]
