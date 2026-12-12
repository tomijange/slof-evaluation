# frontend

The frontend of the OpenTelemetry Demo 3.1.0, with one file changed so that `OTEL_METRIC_EXPORT_INTERVAL` and
`OTEL_METRIC_EXPORT_TIMEOUT` take effect. It is a drop-in image for the `frontend` deployment of chart 0.42.6:
`slo_k8_baseline.yml` builds it in an `image` deployment step, and the Helm values run it in every variant.

## Why

The demo's `Instrumentation.js` builds its own `PeriodicExportingMetricReader` and passes it to `NodeSDK` as
`metricReader`. Its constructor has a fixed default of 60 s and does not read the environment. `NodeSDK` reads
`OTEL_METRIC_EXPORT_INTERVAL` only when it builds the reader itself, without `metricReader` or `metricReaders`
(sdk-node 0.222.0, and still on the main branch of opentelemetry-js and of the demo). So the variable has no effect on
the frontend, and SLOF's `kubernetes_otel_metrics_interval` treatment only restarts it.

A test of the demo's image, each run against its own collector for 150 s:

| image | `OTEL_METRIC_EXPORT_INTERVAL` | exports | spacing |
|---|---|---:|---|
| demo 3.1.0 | not set | 2 | 60 s |
| demo 3.1.0 | 5000 | 2 | 60 s |
| `NodeSDK` from the same image, reader built from the environment | 5000 | 31 | 5 s |

## What changed

`Instrumentation.js` passes `exportIntervalMillis` and `exportTimeoutMillis` from the two variables to the reader, with
the SDK's defaults of 60 s and 30 s when they are not set or not a positive number. The timeout is capped at the
interval, as `NodeSDK` does. The exporter stays OTLP over gRPC to the endpoint the chart sets. Without the variables, the
image behaves as the demo's, so swapping it in does not change the baseline.

The rest of the image is the demo's, pinned by digest.

## Build

```bash
docker build -t slof.local/frontend:3.1.0-interval .
```

`slo_k8_baseline.yml` builds and imports it into the nodes like the other images.
