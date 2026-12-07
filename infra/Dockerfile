# Tooling image: `make bootstrap`, `make spike`, and file ingestion.
#
# All of these must execute INSIDE the docker network: Lakekeeper advertises
# its in-network BASE_URI in /v1/config, so a host-run client follows
# http://lakekeeper:8181 and fails name resolution. Giving them a container is
# not a workaround -- it is how file ingestion will run as an Airflow task.
FROM python:3.12-slim

WORKDIR /work

COPY infra/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY infra/bootstrap.py ./infra/bootstrap.py
COPY infra/spike.py ./infra/spike.py

# No ENTRYPOINT: compose supplies the command, so one image serves both
# bootstrap and the spike.
CMD ["python", "infra/spike.py"]
