//! OTLP export of traces, metrics and logs, configured from the OTEL_* environment variables like the Python service.
//!
//! The chart sets OTEL_EXPORTER_OTLP_ENDPOINT to the gRPC port of the collector, OTEL_SERVICE_NAME and
//! OTEL_RESOURCE_ATTRIBUTES, which the SDK reads itself.

use anyhow::Result;
use opentelemetry::global;
use opentelemetry_appender_tracing::layer::OpenTelemetryTracingBridge;
use opentelemetry_sdk::logs::SdkLoggerProvider;
use opentelemetry_sdk::metrics::SdkMeterProvider;
use opentelemetry_sdk::propagation::TraceContextPropagator;
use opentelemetry_sdk::trace::SdkTracerProvider;
use opentelemetry_sdk::Resource;
use tracing_subscriber::prelude::*;
use tracing_subscriber::{fmt, EnvFilter};

/// Crates whose own logs must not be exported, as exporting them would log again
const QUIET: &str = "h2=off,hyper=off,hyper_util=off,tonic=off,tower=off,opentelemetry=off,opentelemetry_sdk=off";

pub struct OtelGuard {
    tracer_provider: SdkTracerProvider,
    logger_provider: SdkLoggerProvider,
    meter_provider: SdkMeterProvider,
}

impl OtelGuard {
    /// Flush and stop the exporters, the meter last because the others may record metrics while they stop
    pub fn shutdown(self) {
        if let Err(e) = self.tracer_provider.shutdown() {
            eprintln!("Failed to shut down the tracer provider: {e}");
        }
        if let Err(e) = self.logger_provider.shutdown() {
            eprintln!("Failed to shut down the logger provider: {e}");
        }
        if let Err(e) = self.meter_provider.shutdown() {
            eprintln!("Failed to shut down the meter provider: {e}");
        }
    }
}

/// Must run inside the Tokio runtime, the gRPC exporters connect on it
pub fn init() -> Result<OtelGuard> {
    // OTEL_SERVICE_NAME and OTEL_RESOURCE_ATTRIBUTES, as Resource.create({}) of the Python SDK
    let resource = Resource::builder().build();

    global::set_text_map_propagator(TraceContextPropagator::new());
    let tracer_provider = SdkTracerProvider::builder()
        .with_resource(resource.clone())
        .with_batch_exporter(opentelemetry_otlp::SpanExporter::builder().with_tonic().build()?)
        .build();
    global::set_tracer_provider(tracer_provider.clone());

    let meter_provider = SdkMeterProvider::builder()
        .with_resource(resource.clone())
        .with_periodic_exporter(opentelemetry_otlp::MetricExporter::builder().with_tonic().build()?)
        .build();
    global::set_meter_provider(meter_provider.clone());

    let logger_provider = SdkLoggerProvider::builder()
        .with_resource(resource)
        .with_batch_exporter(opentelemetry_otlp::LogExporter::builder().with_tonic().build()?)
        .build();

    // The Python service only sends its logs over OTLP. Stdout gets warnings and errors, so writing to it costs no
    // CPU per request, which would show up in the energy and CPU responses.
    let otel_layer = OpenTelemetryTracingBridge::new(&logger_provider).with_filter(EnvFilter::new(format!("info,{QUIET}")));
    let stdout_layer = fmt::layer().with_writer(std::io::stdout).with_filter(EnvFilter::new("warn"));
    tracing_subscriber::registry().with(otel_layer).with(stdout_layer).init();

    Ok(OtelGuard { tracer_provider, logger_provider, meter_provider })
}
