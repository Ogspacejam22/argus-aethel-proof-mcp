FROM python:3.12-slim

WORKDIR /app
COPY rbn ./rbn
COPY mcp_server.py ./

ENV PYTHONUNBUFFERED=1
ENV PORT=8790
EXPOSE 8790

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8790/health')" || exit 1

CMD ["python", "mcp_server.py"]
