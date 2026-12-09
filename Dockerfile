FROM python:3.13-slim-bookworm AS gradle
ARG GRADLE_DISTRIBUTION=https://downloads.gradle.org/distributions/gradle-8.10.2-bin.zip
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN curl --fail --location --show-error --silent --retry 2 --retry-all-errors \
       --connect-timeout 20 --max-time 900 "$GRADLE_DISTRIBUTION" --output /tmp/gradle.zip \
    && printf '%s  %s\n' 31c55713e40233a8303827ceb42ca48a47267a0ad4bab9177123121e71524c26 /tmp/gradle.zip | sha256sum --check \
    && python -m zipfile -e /tmp/gradle.zip /opt \
    && chmod +x /opt/gradle-8.10.2/bin/gradle

FROM python:3.13-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends git maven openjdk-17-jdk-headless \
    && rm -rf /var/lib/apt/lists/*
COPY --from=gradle /opt/gradle-8.10.2 /opt/gradle
ENV PATH="/opt/gradle/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TESTREPAIR_API_HOST=0.0.0.0 \
    TESTREPAIR_STORAGE_DIR=/var/lib/testrepair/data \
    TESTREPAIR_CONFIG_DIR=/var/lib/testrepair/config
WORKDIR /app
COPY requirements.lock pyproject.toml ./
COPY src/ ./src/
COPY contracts/ ./contracts/
RUN python -m pip install --no-cache-dir -r requirements.lock \
    && python -m pip install --no-cache-dir --no-deps --no-build-isolation . \
    && python -m pip check \
    && groupadd --gid 10001 testrepair \
    && useradd --uid 10001 --gid testrepair --create-home testrepair \
    && install -d -m 700 -o testrepair -g testrepair /var/lib/testrepair/data /var/lib/testrepair/config
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=4s --start-period=10s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/healthz', timeout=3).close()"]
CMD ["python", "-m", "testrepair.api"]
