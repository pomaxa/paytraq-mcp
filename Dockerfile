FROM python:3.13-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY paytraq_mcp ./paytraq_mcp
RUN pip install --no-cache-dir . && useradd --create-home app

USER app
# Needs PAYTRAQ_CLIENT_ID and PAYTRAQ_CLIENT_SECRET at runtime (no Keychain in containers).
ENTRYPOINT ["paytraq-mcp"]
