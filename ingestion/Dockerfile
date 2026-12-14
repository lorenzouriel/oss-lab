# Image for every ingestion service (CDC, Mongo, files, telemetry).
FROM python:3.12-slim

WORKDIR /opt/ingestion
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . /opt/ingestion
ENV PYTHONPATH=/opt/ingestion PYTHONUNBUFFERED=1

# Each service picks its own module, e.g. telemetry.sink
CMD ["python", "-m", "telemetry.sink"]
