FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*

ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 \
    PATH="/usr/lib/jvm/java-17-openjdk-amd64/bin:${PATH}" \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir pyspark==3.5.7

WORKDIR /app
COPY 02_spark/commerce_batch.py /app/commerce_batch.py

ENTRYPOINT ["python", "/app/commerce_batch.py"]
