# The image of the bot plus the API packages. `scripts/personal-api.py setup` builds it; the code is mounted, not copied.
ARG BASE
FROM ${BASE}
COPY api-requirements.txt /opt/api-requirements.txt
RUN python -m pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes -r /opt/api-requirements.txt \
 && python -m pip check
