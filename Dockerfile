FROM tiangolo/uvicorn-gunicorn-fastapi:python3.9

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y \
    build-essential gcc \
    poppler-utils ghostscript \
    libmagic1 \
    libglib2.0-0 libxrender1 libxext6 libsm6 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY ./requirements.txt /app/requirements.txt
RUN pip install --upgrade pip && pip install --no-cache-dir -r /app/requirements.txt
COPY . /app
ENV PYTHONPATH=/app
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
