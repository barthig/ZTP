FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-test.txt
COPY shop ./shop
COPY catalog.py ./
COPY tests ./tests
COPY db ./db
CMD ["uvicorn", "shop.http:app", "--host", "0.0.0.0", "--port", "8000"]

