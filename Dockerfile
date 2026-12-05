FROM node:22-bookworm-slim AS web
WORKDIR /src
COPY web/package.json web/package-lock.json ./web/
RUN npm ci --prefix web
COPY web ./web
RUN npm run build --prefix web

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV LLM_BACKEND=mock
ENV METRICS_AGENT_ROOT=/app
ENV DO_NOT_TRACK=1
ENV SLAYER_USAGE_REPORTING=off
COPY pyproject.toml ./
COPY metrics_agent ./metrics_agent
COPY warehouse ./warehouse
COPY semantic ./semantic
COPY evals ./evals
RUN pip install --no-cache-dir .
COPY --from=web /src/web/dist ./web/dist
EXPOSE 8000
CMD ["python", "-m", "metrics_agent", "demo"]
