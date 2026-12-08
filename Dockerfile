FROM node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS web
WORKDIR /src
COPY web/package.json web/package-lock.json ./web/
RUN npm ci --prefix web
COPY web ./web
RUN npm run build --prefix web

FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV LLM_BACKEND=mock
ENV METRICS_AGENT_ROOT=/app
ENV DO_NOT_TRACK=1
ENV SLAYER_USAGE_REPORTING=off
# Inside the container the server must listen on all interfaces so the published port reaches it.
# docker-compose.yml publishes that port on the host's loopback only.
ENV HOST=0.0.0.0
RUN groupadd --system app && useradd --system --gid app --home-dir /app --shell /usr/sbin/nologin app
COPY pyproject.toml ./
COPY metrics_agent ./metrics_agent
COPY warehouse ./warehouse
COPY semantic ./semantic
COPY evals ./evals
RUN pip install --no-cache-dir .
COPY --from=web /src/web/dist ./web/dist
# The demo builds the DuckDB warehouse and SLayer storage under /app at start-up.
RUN chown -R app:app /app
USER app
EXPOSE 8000
CMD ["python", "-m", "metrics_agent", "demo"]
