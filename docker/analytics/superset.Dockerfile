# The official Superset image ships no database drivers - not even psycopg2 for
# its own metadata database. Superset expects each deployment to build in the
# drivers it needs, so this is the supported path, not a workaround.
ARG SUPERSET_IMAGE=apache/superset:5.0.0
FROM ${SUPERSET_IMAGE}

USER root
# psycopg2-binary: Superset's own metadata DB. trino: the lakehouse query engine
# (PLAN.md 9.2) - it provides the trino:// SQLAlchemy dialect.
# The venv at /app/.venv is uv-created and ships no pip, and uv is not on PATH
# in the runtime image - so bootstrap pip first.
RUN python -m ensurepip --upgrade \
 && python -m pip install --no-cache-dir "psycopg2-binary==2.9.10" "trino[sqlalchemy]==0.336.0"
USER superset
