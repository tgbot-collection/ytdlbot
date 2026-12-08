FROM python:3.12-slim AS pybuilder
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim AS runner
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY --from=denoland/deno:2.5.6 /usr/bin/deno /usr/local/bin/deno
COPY --from=pybuilder /build/.venv /app/.venv
COPY src /app
COPY main.py /app/main.py
ENV PATH="/app/.venv/bin:$PATH"
CMD ["python", "main.py"]
