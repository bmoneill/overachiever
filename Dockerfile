FROM python:3.14-slim AS base

RUN addgroup --system app && adduser --system --ingroup app app

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY .env .
COPY scripts/ ./scripts/
COPY start.sh .

# The application writes its database and downloaded images here
RUN mkdir -p /app/data /app/src/static/img \
    && chown app:app /app/data /app/src/static/img

USER app

EXPOSE 8001

ENV FLASK_APP=/app/__main__.py
ENV DATABASE=/app/data/overachiever.db

CMD ["bash", "start.sh"]
