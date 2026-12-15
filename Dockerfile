FROM mcr.microsoft.com/playwright/python:v1.48.0-noble

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY fb_bot.py config.json ./

ENV DATA_DIR=/app/data
# Run every 30 minutes in a lightweight shell loop
CMD ["sh", "-c", "while true; do python fb_bot.py; sleep 1800; done"]