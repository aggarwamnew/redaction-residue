# Span service. Text in, spans out.
#
# Deliberately does NOT install PyMuPDF. The service never touches a PDF: the browser
# renders and extracts, and only text crosses the wire. Leaving the PDF library out keeps
# the image small and makes the boundary structural rather than a promise in a README.

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NITRO_CACHE_DIR=/tmp/nitro_cache

WORKDIR /app

COPY service/requirements.txt ./service/requirements.txt
RUN pip install --no-cache-dir -r service/requirements.txt \
 && python -m spacy download en_core_web_lg

COPY residue/ ./residue/
COPY service/ ./service/

# Run as a non-root user. Cloud Run does not require it; defence in depth costs nothing.
RUN useradd -m app && chown -R app:app /app
USER app

# Cloud Run injects PORT. The spaCy model is the memory cost and every worker pays it,
# so keep the worker count low and let threads absorb concurrency. Needs ~2Gi.
ENV PORT=8080
CMD exec gunicorn --bind :$PORT --workers 2 --threads 8 --timeout 60 \
    --access-logfile /dev/null service.app:app
