# The frontend of the OpenTelemetry Demo 3.1.0 with an Instrumentation.js that honours OTEL_METRIC_EXPORT_INTERVAL and
# OTEL_METRIC_EXPORT_TIMEOUT. Everything else is the image of the demo: only that file is replaced. See README.md.
#
# The image is distroless, without a shell, so this only copies the file.

FROM ghcr.io/open-telemetry/demo:3.1.0-frontend@sha256:28358db4620686eda30dfabfc770b9ff0db73819ebac0895064271b446110289

COPY --chown=65532:65532 Instrumentation.js /app/Instrumentation.js
