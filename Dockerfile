FROM python:3.12.8-slim
WORKDIR /app
COPY pyproject.toml requirements.lock ./
COPY src ./src
COPY data ./data
RUN python -m pip install --no-cache-dir --upgrade pip==24.3.1 && \
    python -m pip install --no-cache-dir .
CMD ["python", "-m", "voiceguard.cli", "--input", "data/sample_calls.jsonl", "--output", "report.json"]
