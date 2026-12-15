FROM python:3.12-slim
WORKDIR /app
COPY services/common/requirements.txt common/requirements.txt
COPY services/customer/requirements.txt customer/requirements.txt
RUN pip install --no-cache-dir -r customer/requirements.txt
COPY services/common/commerce.py /app/commerce.py
COPY services/customer /app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
