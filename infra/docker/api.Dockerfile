FROM python:3.13-slim
WORKDIR /app
COPY backend /app/backend
RUN pip install --no-cache-dir ./backend && useradd --create-home tracebite \
    && mkdir /app/private && chown tracebite:tracebite /app/private
COPY database /app/database
COPY scientific_knowledge /app/scientific_knowledge
USER tracebite
CMD ["uvicorn", "trace_bite.main:app", "--host", "0.0.0.0", "--port", "8000"]
