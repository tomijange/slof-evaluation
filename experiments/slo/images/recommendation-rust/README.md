# recommendation-rust

The recommendation service of the OpenTelemetry Demo 3.1.0 (`src/recommendation`, Python), rewritten in Rust. It is a
drop-in image for the `recommendation` deployment of chart 0.42.6: `slo_k8_baseline.yml` builds it in an `image`
deployment step and swaps it in with the `deployment_image` treatment.

## What is the same

- **gRPC API:** `oteldemo.RecommendationService/ListRecommendations` and `grpc.health.v1.Health`, from `proto/demo.proto` of demo 3.1.0.
- **Environment:** `OTEL_SERVICE_NAME`, `RECOMMENDATION_PORT`, `PRODUCT_CATALOG_ADDR`, `FLAGD_HOST`, `FLAGD_PORT` and the
  `OTEL_EXPORTER_OTLP_*` variables, as the chart sets them. It listens on `[::]`.
- **Logic:** it lists the products of the catalog, leaves out the requested ones and returns up to 5 at random. Like the
  Python service, it joins the requested ids and splits them at commas, so with more than one requested id none is left out.
- **Feature flag `recommendationCacheFailure`:** the same cache leak. Half of the requests miss, and each miss adds the
  catalog and a quarter of the cache again. The cache holds pointers to shared ids like a Python list, so it grows
  at the same rate. In a test with a 500Mi limit, both services were OOM-killed after about 120 requests.
- **Telemetry over OTLP gRPC:** the server span `/oteldemo.RecommendationService/ListRecommendations`, the client
  span `/oteldemo.ProductCatalogService/ListProducts` with W3C trace context, and `get_product_list` with the
  `demo.*` attributes. Also the `feature_flag` span event, the counter `demo.recommendation.requests`, and the log
  messages with trace correlation.

## What differs

- No Python runtime metrics (`process.runtime.cpython.*`), which come from the auto-instrumentation of the Python image.
- Stdout only gets warnings and errors. The Python service writes nothing to stdout either, its logs go over OTLP.
- Idle memory is about 4 MiB, against about 45 MiB for the Python service.

## Build

The Dockerfile builds on the machine's platform and cross-compiles to the target platform:

```bash
docker buildx build --platform linux/amd64 -t slof.local/recommendation-rust:0.1.0 --load .
```

`Cargo.lock` pins the dependencies. Change the version in `Cargo.toml` and the image tag in the spec together, so runs
with different code don't share a tag.
