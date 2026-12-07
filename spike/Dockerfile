# Runner for the Phase 0 gate and for `make bootstrap`.
#
# Both must execute INSIDE the docker network: Lakekeeper advertises its
# in-network BASE_URI in /v1/config, so a host-run client follows
# http://lakekeeper:8181 and fails name resolution. Giving them a container is
# not a workaround -- it is how file ingestion will run as an Airflow task.
FROM python:3.12-slim

WORKDIR /work

COPY spike/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY spike/run.py ./spike/run.py
COPY infra/lakekeeper/bootstrap.py ./infra/lakekeeper/bootstrap.py

# No ENTRYPOINT: compose supplies the command, so one image serves both
# `make bootstrap` and `make spike`.
CMD ["python", "spike/run.py"]
