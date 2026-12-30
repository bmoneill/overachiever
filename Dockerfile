FROM python:3.14-slim AS base

RUN addgroup --system app && adduser --system --ingroup app app

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY scripts/ ./scripts/
COPY start.sh .

RUN mkdir -p /app/data && chown app:app /app/data

# The app downloads game icons and avatars into this folder at runtime.
RUN mkdir -p /app/src/static/img && chown -R app:app /app/src/static/img

USER app

EXPOSE 8001

ENV FLASK_APP=src
ENV DATABASE=/app/data/overachiever.db

# Docker only reports the result, and does not restart an unhealthy container.
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s \
    CMD ["python", "-m", "scripts.healthcheck"]

CMD ["bash", "start.sh"]
