FROM python:3.12-slim
WORKDIR /app
# Phông có dấu tiếng Việt cho PDF trong gói hồ sơ chuyến bay
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY b1 ./b1
COPY config ./config
# Hợp đồng giao diện: B1 kiểm bản ghi I-06, mẫu I-07 theo lược đồ trong các tệp này
COPY api ./api
RUN useradd -r b1 && chown -R b1 /app
USER b1
EXPOSE 8000
CMD ["uvicorn", "--factory", "b1.app:create_app", "--host", "0.0.0.0", "--port", "8000"]
