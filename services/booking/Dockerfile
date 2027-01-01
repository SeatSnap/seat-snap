# Build from the repo root:  docker build -f services/booking/Dockerfile .
FROM python:3.12.8-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
WORKDIR /srv/services/booking
COPY libs/seatsnap-common /srv/libs/seatsnap-common
COPY services/booking/pyproject.toml services/booking/uv.lock ./
RUN uv sync --frozen --no-dev --no-editable
COPY services/booking/app ./app
COPY services/booking/migrations ./migrations

FROM python:3.12.8-slim-bookworm
RUN useradd -r -u 10001 app
WORKDIR /srv/services/booking
COPY --from=build /srv/services/booking /srv/services/booking
ENV PATH="/srv/services/booking/.venv/bin:$PATH" PYTHONUNBUFFERED=1
ARG APP_VERSION=dev
ARG GIT_SHA=local
ENV APP_VERSION=$APP_VERSION GIT_SHA=$GIT_SHA
USER 10001
EXPOSE 8000
# Live streams stay open, so stopping the service must not wait for them to end.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "5"]
