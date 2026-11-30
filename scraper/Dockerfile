# flashscore-scraper (https://github.com/omkarcloud/flashscore-scraper) fixado num commit
# conhecido, para que uma mudança no repositório não quebre o sistema sem aviso.
FROM python:3.12-slim

ARG SCRAPER_REF=6b8a517381576b7a7a0f45ad4a23a9780fa26b72
ENV PYTHONUNBUFFERED=1 PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/omkarcloud/flashscore-scraper.git /app \
    && cd /app && git checkout "$SCRAPER_REF"
WORKDIR /app
RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000
CMD ["python", "run.py"]
