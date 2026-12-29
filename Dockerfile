# The MCP server over HTTP at :8000/mcp. It has no login of its own, so put it behind a proxy that does rate limiting.
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[mcp]" && useradd -r app
USER app
EXPOSE 8000
CMD ["feasibly", "mcp", "--http", "0.0.0.0:8000"]
