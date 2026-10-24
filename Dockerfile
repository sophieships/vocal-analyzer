# syntax=docker/dockerfile:1.7

# ---------- frontend ----------
FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY vite.config.ts tsconfig.json ./
COPY web ./web
COPY src/vocal_analyzer/web/static ./src/vocal_analyzer/web/static
RUN npm run typecheck && npm run build

# ---------- builder ----------
FROM python:3.11-slim-bookworm AS builder
ARG TARGETARCH

# Build toolchain — only needed on arm64 because praat-parselmouth
# ships no Linux aarch64 wheel (amd64 gets manylinux2014_x86_64), so
# uv falls back to a scikit-build/CMake compile. amd64 skips this step
# entirely (saves ~3 min and ~250 MB in the builder layer). Either way,
# the runtime stage never sees these tools.
RUN if [ "$TARGETARCH" = "arm64" ]; then \
        apt-get update \
        && apt-get install -y --no-install-recommends \
            build-essential cmake ninja-build \
        && rm -rf /var/lib/apt/lists/*; \
    fi

COPY --from=ghcr.io/astral-sh/uv:0.9.16 /uv /uvx /usr/local/bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

ARG EXTRAS=web

WORKDIR /build

COPY pyproject.toml uv.lock README.md ./

RUN --mount=type=cache,target=/root/.cache/uv \
    EXTRA_FLAGS=$(printf -- '--extra %s ' $(echo "$EXTRAS" | tr ',' ' ')) \
    && uv sync --frozen --no-dev --no-editable --no-install-project $EXTRA_FLAGS

COPY src ./src
COPY --from=frontend /build/src/vocal_analyzer/web/build ./src/vocal_analyzer/web/build
COPY benchmarks ./benchmarks
COPY scripts/build_docs.py scripts/hatch_build.py ./scripts/
COPY docs/user ./docs/user

# The builder has no .git; scripts/hatch_build.py stamps this revision into the wheel.
ARG VOCAL_ANALYZER_REVISION=""

RUN --mount=type=cache,target=/root/.cache/uv \
    EXTRA_FLAGS=$(printf -- '--extra %s ' $(echo "$EXTRAS" | tr ',' ' ')) \
    && uv sync --frozen --no-dev --no-editable --inexact --only-install-project $EXTRA_FLAGS

# ---------- runtime ----------
FROM python:3.11-slim-bookworm AS runtime

ARG EXTRAS=web

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && case ",$EXTRAS," in *,transcribe,*) apt-get install -y --no-install-recommends ffmpeg ;; esac \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 vocal \
    && useradd --system --uid 10001 --gid vocal --create-home --home-dir /home/vocal --shell /usr/sbin/nologin vocal \
    && install -d -o vocal -g vocal /data /config /cache /app

COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/vocal-analyzer-entrypoint
COPY --from=builder /opt/venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XDG_DATA_HOME=/data \
    XDG_CONFIG_HOME=/config \
    XDG_CACHE_HOME=/cache \
    HF_HOME=/cache/huggingface \
    VOCAL_ANALYZER_MODEL_CACHE=/cache/vocal-analyzer/models

WORKDIR /app
USER vocal

EXPOSE 8642

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8642/api/v1/health || exit 1

ENTRYPOINT ["vocal-analyzer-entrypoint"]
CMD ["vocal-analyzer", "serve", "--host", "0.0.0.0", "--port", "8642", "--no-open"]
