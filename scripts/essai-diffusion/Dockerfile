# Une petite image pour l'essai du chart diffusion : le même code que celle de
# l'Atelier, sans ses outils. Construite depuis la racine du dépôt.
FROM python:3.12-slim
RUN pip install --quiet --no-cache-dir starlette httpx uvicorn pydantic python-multipart
COPY atelier-src/mcp_gateway /opt/atelier/src/mcp_gateway
ENV PYTHONPATH=/opt/atelier/src
