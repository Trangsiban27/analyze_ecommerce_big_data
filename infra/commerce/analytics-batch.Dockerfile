FROM eclipse-temurin:17-jre-jammy

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*

ENV JAVA_HOME=/opt/java/openjdk \
    PYTHONUNBUFFERED=1

RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir pyspark==3.5.7

ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /app
COPY 02_spark/commerce_batch.py /app/commerce_batch.py
COPY artifacts/v6/research/commerce-reference/g0-h60-train-sa-distribution-v2.json /app/commerce-reference.json

ENTRYPOINT ["python", "/app/commerce_batch.py"]
