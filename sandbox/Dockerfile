FROM python:3.12-slim

RUN pip install --no-cache-dir \
    "pytest==8.*" \
    "pytest-json-report==1.*" \
    "coverage==7.*"

RUN useradd -m runner
USER runner
WORKDIR /workspace

# Usage (from the backend):
# docker run --rm --network none --user UID:GID --memory 256m --cpus 0.5 \
#   --pids-limit 128 --read-only --tmpfs /tmp:rw,size=64m \
#   -v $WORKDIR:/workspace:ro -v $OUTDIR:/out:rw -w /workspace mentor-sandbox:latest \
#   timeout 20 python -m pytest -q -p no:cacheprovider --json-report --json-report-file=/out/report.json
