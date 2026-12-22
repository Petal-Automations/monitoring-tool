# One image for the API, the worker, the scheduler and the migration job. The command differs.
FROM python:3.13-slim AS build
WORKDIR /app
RUN pip install --no-cache-dir uv==0.11.32
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.13-slim
# The runtime needs no package manager, so its vulnerabilities do not ship either.
RUN pip uninstall -y pip && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin workpulse
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--ws-max-size", "16384", "--timeout-graceful-shutdown", "20"]
