FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app
COPY pyproject.toml README.md /app/
COPY src /app/src
RUN uv pip install --system --no-cache .

ENV PYTHONUNBUFFERED=1
EXPOSE 9423
CMD ["jobspy-mcp", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "9423"]
