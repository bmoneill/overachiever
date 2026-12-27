#!/bin/bash
# Starts the image compressor and the web server.

set -euo pipefail

# The paths below are relative to the repository.
cd "$(dirname "${BASH_SOURCE[0]}")"

GUNICORN_BIND="${GUNICORN_BIND:-0.0.0.0:8001}"
GUNICORN_WORKERS="${GUNICORN_WORKERS:-2}"
GUNICORN_THREADS="${GUNICORN_THREADS:-4}"
export COMPRESSOR_WORKERS="${COMPRESSOR_WORKERS:-4}"

# The Docker image installs the requirements without a virtual environment.
if [[ -f .venv/bin/activate ]]; then
    source .venv/bin/activate
fi

python -m scripts.image_compressor &

# "exec" lets signals, such as the one "docker stop" sends, reach gunicorn.
exec gunicorn --bind "$GUNICORN_BIND" --workers "$GUNICORN_WORKERS" \
    --threads "$GUNICORN_THREADS" --worker-class gthread src:app
