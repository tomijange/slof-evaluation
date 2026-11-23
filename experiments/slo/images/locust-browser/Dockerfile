# Locust with Playwright and Chromium, for the browser users of locust_otel_demo.py.
#
# Based on the locustio/locust image oxn pins, so the HTTP users and oxn_metrics.py run on the same Locust version as
# without a browser. oxn mounts the locust files into /home/locust and starts locust with absolute paths.
# Versions of locust-plugins and Playwright as in the load generator of the OpenTelemetry Demo 3.1.0.

FROM docker.io/locustio/locust:2.37.9

USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
RUN pip install --no-cache-dir locust==2.37.9 "locust-plugins[playwright]==5.0.3" playwright==1.61.0 \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*
USER locust
