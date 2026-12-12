# syntax=docker/dockerfile:1.7

# ---------- frontend ----------
FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts
COPY vite.config.ts tsconfig.json DATA-NOTICES.md ./
COPY web ./web
COPY src/vocal_analyzer/web/static ./src/vocal_analyzer/web/static
RUN npm run typecheck && npm run build

# ---------- rust toolchain ----------
# The toolchain rust/rust-toolchain.toml pins, with only the minimal profile (rustc, cargo
# and the standard library) because the image builds no WebAssembly and runs no lints.
# Its layers depend on nothing but the base image, the rustup pin and the toolchain pin,
# so the Docker layer cache keeps the download across builds until either pin changes.
FROM python:3.11-slim-bookworm AS rust-toolchain
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
ENV RUSTUP_HOME=/opt/rust/rustup \
    CARGO_HOME=/opt/rust/cargo \
    PATH="/opt/rust/cargo/bin:$PATH"
COPY scripts/install_rustup.sh /tmp/install_rustup.sh
RUN /tmp/install_rustup.sh
COPY rust/rust-toolchain.toml /tmp/rust-toolchain.toml
# RUSTUP_TOOLCHAIN names the pinned channel, so cargo under rust/ uses it without the
# components and targets the toolchain file lists for development.
RUN channel="$(sed -n 's/^channel = "\(.*\)"$/\1/p' /tmp/rust-toolchain.toml)" \
    && rustup toolchain install "$channel" --profile minimal --no-self-update \
    && echo "$channel" > /opt/rust/channel

FROM ghcr.io/astral-sh/uv:0.13.5 AS uv

# ---------- core: the Rust binding's wheel ----------
FROM rust-toolchain AS core
COPY --from=uv /uv /usr/local/bin/
ENV UV_PYTHON_DOWNLOADS=never
WORKDIR /build
COPY rust ./rust
COPY src/vocal_analyzer/perception/artifacts ./src/vocal_analyzer/perception/artifacts
RUN --mount=type=cache,target=/opt/rust/cargo/registry \
    --mount=type=cache,target=/root/.cache/uv \
    RUSTUP_TOOLCHAIN="$(cat /opt/rust/channel)" \
    uv build --wheel --out-dir /wheels rust/crates/vocal-core-py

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

COPY --from=uv /uv /uvx /usr/local/bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

ARG EXTRAS=web

WORKDIR /build

COPY pyproject.toml uv.lock README.md LICENSE DATA-NOTICES.md ./

RUN --mount=type=cache,target=/root/.cache/uv \
    EXTRA_FLAGS=$(printf -- '--extra %s ' $(echo "$EXTRAS" | tr ',' ' ')) \
    && uv sync --frozen --no-dev --no-editable --no-install-project \
        --no-install-package vocal-analyzer-core $EXTRA_FLAGS

COPY src ./src
COPY --from=frontend /build/src/vocal_analyzer/web/build ./src/vocal_analyzer/web/build
COPY benchmarks/baselines ./benchmarks/baselines
COPY scripts/build_docs.py scripts/hatch_build.py ./scripts/
COPY docs/user ./docs/user

# The builder has no .git; scripts/hatch_build.py stamps this revision into the wheel.
ARG VOCAL_ANALYZER_REVISION=""

RUN --mount=type=cache,target=/root/.cache/uv \
    EXTRA_FLAGS=$(printf -- '--extra %s ' $(echo "$EXTRAS" | tr ',' ' ')) \
    && uv sync --frozen --no-dev --no-editable --inexact --only-install-project $EXTRA_FLAGS

# The binding the core stage built; the lockfile's other packages are installed already.
RUN --mount=type=bind,from=core,source=/wheels,target=/wheels \
    uv pip install --python /opt/venv/bin/python --no-deps /wheels/vocal_analyzer_core-*.whl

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
