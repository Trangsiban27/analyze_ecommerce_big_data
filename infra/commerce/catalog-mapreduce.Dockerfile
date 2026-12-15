FROM python:3.11-slim-bookworm
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless curl \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "pyspark==3.5.9" "pymongo>=4.10,<5"

RUN set -eu; \
    mkdir /opt/mongo-jars; \
    maven=https://repo.maven.apache.org/maven2/org/mongodb; \
    connector=mongo-spark-connector_2.12; \
    curl -fsSL --retry 3 "$maven/spark/$connector/10.4.0/$connector-10.4.0.jar" \
      -o "/opt/mongo-jars/$connector.jar"; \
    for jar in bson bson-record-codec mongodb-driver-core mongodb-driver-sync; do \
      curl -fsSL --retry 3 "$maven/$jar/5.1.4/$jar-5.1.4.jar" -o "/opt/mongo-jars/$jar.jar"; \
    done

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY services/catalog/catalog_price_bands.py 02_spark/catalog_price_facets.py /app/
CMD ["python", "catalog_price_facets.py"]
