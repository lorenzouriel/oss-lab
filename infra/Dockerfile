FROM python:3.12-slim

WORKDIR /work

COPY infra/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY infra/scripts/ ./infra/scripts/

CMD ["python", "infra/scripts/spike.py"]
