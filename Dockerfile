# syntax=docker/dockerfile:1
#
# Test-runner image: Python 3.12 + pinned Chrome for Testing + matching chromedriver.
# Chrome for Testing is published for linux x86_64 only, so build with
# `--platform linux/amd64` (required on Apple Silicon, where it runs under emulation).
FROM python:3.12-slim-bookworm

# One version selects both Chrome and its matching chromedriver.
ARG CHROME_VERSION=158.0.8127.109
ARG VCS_REF=unknown
ARG BUILD_DATE=unknown

LABEL org.opencontainers.image.title="briefcam-automation" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      com.briefcam.chrome-version="${CHROME_VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Shared libraries Chrome needs, plus tools to fetch and unpack the pinned builds.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl unzip fonts-liberation \
        libasound2 libatk-bridge2.0-0 libatk1.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 \
        libgbm1 libglib2.0-0 libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 \
        libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2 \
    && rm -rf /var/lib/apt/lists/*

# Download once at build time; nothing is fetched when the container runs.
RUN set -eux; \
    base="https://storage.googleapis.com/chrome-for-testing-public/${CHROME_VERSION}/linux64"; \
    curl -fsSL "${base}/chrome-linux64.zip" -o /tmp/chrome.zip; \
    curl -fsSL "${base}/chromedriver-linux64.zip" -o /tmp/chromedriver.zip; \
    unzip -q /tmp/chrome.zip -d /opt; \
    unzip -q /tmp/chromedriver.zip -d /opt; \
    mv /opt/chrome-linux64 /opt/chrome; \
    mv /opt/chromedriver-linux64 /opt/chromedriver; \
    rm /tmp/chrome.zip /tmp/chromedriver.zip; \
    /opt/chrome/chrome --version; \
    /opt/chromedriver/chromedriver --version

# Non-root user. HOME is world-writable so the container also works with `--user <host uid>`.
RUN useradd --uid 1000 --create-home automation \
    && mkdir -p /app/artifacts /home/runtime \
    && chmod 1777 /home/runtime
ENV HOME=/home/runtime

WORKDIR /app

# Dependencies first so this layer is cached until the pins change.
COPY requirements.txt requirements-dev.txt ./
RUN pip install -r requirements-dev.txt

COPY pyproject.toml .env.dev .env.test ./
COPY src ./src
COPY tools ./tools
COPY examples ./examples
COPY terraform ./terraform
COPY tests ./tests
RUN pip install --no-deps -e . \
    && chown -R automation:automation /app

ENV AUTOMATION_ENV=test \
    AUTOMATION_HEADLESS=true \
    AUTOMATION_CHROME_BINARY=/opt/chrome/chrome \
    AUTOMATION_CHROMEDRIVER_PATH=/opt/chromedriver/chromedriver \
    AUTOMATION_CHROME_NO_SANDBOX=true \
    PYTEST_ADDOPTS="-p no:cacheprovider"

USER automation

# Mount the host artifacts directory here: -v "$PWD/artifacts:/app/artifacts"
VOLUME ["/app/artifacts"]

# Exec form with no shell wrapper: the container exit code is pytest's exit code.
ENTRYPOINT ["python", "-m", "pytest"]
CMD []
