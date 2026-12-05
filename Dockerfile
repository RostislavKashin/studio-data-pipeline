FROM python:3.12.16-slim-bookworm AS tests
WORKDIR /opt/studio
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-test.txt
COPY studio_pipeline ./studio_pipeline
COPY sql ./sql
COPY tests ./tests
COPY data/inbox/demo.csv ./data/inbox/demo.csv
COPY pyproject.toml .
CMD ["python", "-m", "pytest", "-q"]

FROM apache/airflow:3.1.8-python3.12 AS airflow
WORKDIR /opt/airflow
COPY requirements.txt /tmp/studio-requirements.txt
RUN pip install --no-cache-dir 'apache-airflow==3.1.8' 'psycopg2-binary==2.9.11' \
    'asyncpg==0.31.0' -r /tmp/studio-requirements.txt
COPY studio_pipeline /opt/studio/studio_pipeline
COPY dags /opt/airflow/dags
ENV PYTHONPATH=/opt/studio
