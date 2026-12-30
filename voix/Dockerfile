# syntax=docker/dockerfile:1
# Service voix : les moteurs d'écoute (sherpa-onnx, onnxruntime) et le programme compilé Pocket TTS.
# Les modèles ne sont pas dans l'image : le service les télécharge sur son volume et les vérifie.
# Se construit depuis le dossier voix/.
FROM python:3.13-slim-bookworm

# Pocket TTS 3.3.0, publié avec la version v4.0.1 de kyutai-labs/pocket-tts : l'archive est vérifiée.
ADD --checksum=sha256:9abff0aa138a804e44052952d8c3bdaae247fb267ca8f4b83fe178897d1a0559 \
    https://github.com/kyutai-labs/pocket-tts/releases/download/v4.0.1/pocket-tts-3.3.0-x86_64-unknown-linux-gnu.tar.gz \
    /tmp/pocket-tts.tar.gz
# Le programme et sa licence.
RUN mkdir -p /opt/pocket-tts \
    && tar -xzf /tmp/pocket-tts.tar.gz -C /opt/pocket-tts --strip-components=1 \
    && rm /tmp/pocket-tts.tar.gz

WORKDIR /opt/atelier-voix
COPY pyproject.toml ./
COPY atelier_voix ./atelier_voix
RUN pip install --no-cache-dir ".[moteurs]"

# Un fil par calcul de numpy et consorts : les moteurs règlent les leurs.
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "-m", "atelier_voix"]
