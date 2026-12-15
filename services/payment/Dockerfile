FROM python:3.12-slim
WORKDIR /app
COPY services/common/requirements.txt common/requirements.txt
COPY services/payment/requirements.txt payment/requirements.txt
RUN pip install --no-cache-dir -r payment/requirements.txt
COPY services/common/commerce.py /app/commerce.py
COPY services/payment /app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
