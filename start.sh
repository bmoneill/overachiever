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

# The compressor stops once this process ends, which "exec" below turns into
# gunicorn. Nothing else would stop it, as gunicorn does not know about it.
COMPRESSOR_PARENT_PID=$$ python -m scripts.image_compressor &

# "exec" lets signals, such as the one "docker stop" sends, reach gunicorn.
# The control socket, for gunicornc, is not used.  It needs a home directory,
# which the user of the Docker image does not have.
exec gunicorn --bind "$GUNICORN_BIND" --workers "$GUNICORN_WORKERS" \
    --threads "$GUNICORN_THREADS" --worker-class gthread \
    --no-control-socket src:app
