FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /build

COPY pyproject.toml uv.lock ./
COPY backend/app backend/app
RUN uv sync --frozen --no-editable --no-cache

FROM python:3.15-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b

LABEL org.opencontainers.image.title="Immich Library Converter"
LABEL org.opencontainers.image.description="Web UI for batch-transcoding an Immich library to JPEG XL, AV1 and HEVC"
LABEL org.opencontainers.image.source="https://github.com/fabianwimberger/immich-convert-originals"
LABEL org.opencontainers.image.licenses="MIT"

ENV PYTHONUNBUFFERED=1
ENV PATH="/opt/venv/bin:$PATH"

RUN apk add --no-cache \
        libjxl-tools \
        imagemagick imagemagick-heic imagemagick-jxl imagemagick-webp imagemagick-tiff \
        exiftool \
        ffmpeg \
    && mkdir -p /usr/share/licenses \
    && : > /usr/share/licenses/APK_PACKAGES.txt \
    && pkg= version= license= origin= \
    && while IFS=: read -r key value || [ -n "$key" ]; do \
         case "$key" in \
           P) pkg="$value" ;; \
           V) version="$value" ;; \
           L) license="$value" ;; \
           o) origin="$value" ;; \
           "") if [ -n "$pkg" ] && [ -n "$license" ]; then \
                 printf '%s %s\n  License: %s\n  Origin: %s\n' "$pkg" "$version" "$license" "$origin" \
                   >> /usr/share/licenses/APK_PACKAGES.txt; \
               fi; pkg= version= license= origin= ;; \
         esac; \
       done < /lib/apk/db/installed \
    && if [ -n "$pkg" ] && [ -n "$license" ]; then \
         printf '%s %s\n  License: %s\n  Origin: %s\n' "$pkg" "$version" "$license" "$origin" \
           >> /usr/share/licenses/APK_PACKAGES.txt; \
       fi \
    && test -s /usr/share/licenses/APK_PACKAGES.txt

COPY --from=builder /opt/venv /opt/venv

RUN adduser -D -u 1000 -s /bin/sh appuser

RUN mkdir -p /app/data /app/temp

COPY backend/app /app/backend/app
COPY frontend /app/frontend
RUN chown -R appuser:appuser /app

# Copy license files for compliance
COPY NOTICE DOCKER_LICENSES.md /app/

WORKDIR /app/backend
USER appuser

ENV DATABASE_PATH=/app/data/app.db
ENV TEMP_DIR=/app/temp
ENV FRONTEND_DIR=/app/frontend

EXPOSE 8000

ENTRYPOINT ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
