# Build from the repo root:  docker build -f services/inventory/Dockerfile .
FROM python:3.12.8-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY libs/seatsnap-common /libs/seatsnap-common
COPY services/inventory/pyproject.toml services/inventory/uv.lock ./
RUN uv sync --frozen --no-dev --no-editable
COPY services/inventory/app ./app
COPY services/inventory/migrations ./migrations

FROM python:3.12.8-slim-bookworm
RUN useradd -r -u 10001 app
WORKDIR /app
COPY --from=build /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
