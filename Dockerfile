FROM python:3.12-alpine AS pybuilder
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /build
RUN apk add --no-cache alpine-sdk python3-dev musl-dev linux-headers
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-alpine AS runner
WORKDIR /app
RUN apk add --no-cache ffmpeg aria2 libstdc++
COPY --from=pybuilder /build/.venv /app/.venv
COPY src /app
ENV PATH="/app/.venv/bin:$PATH"
CMD ["python", "role.py"]
