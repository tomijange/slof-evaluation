//! The recommendation service of the OpenTelemetry Demo in Rust
//!
//! Reads the environment variables the chart sets for the Python service: OTEL_SERVICE_NAME, PRODUCT_CATALOG_ADDR,
//! RECOMMENDATION_PORT, FLAGD_HOST, FLAGD_PORT and the OTEL_EXPORTER_OTLP_* ones.

use std::env;
use std::net::{Ipv4Addr, Ipv6Addr, SocketAddr};
use std::sync::Arc;

use anyhow::{Context, Result};
use tokio::net::TcpListener;
use tokio_stream::wrappers::TcpListenerStream;
use tonic::transport::{Endpoint, Server};
use tracing::info;

mod flags;
mod service;
mod telemetry;

pub mod pb {
    tonic::include_proto!("oteldemo");
}

use pb::recommendation_service_server::RecommendationServiceServer;
use service::Recommendation;

fn must_map_env(key: &str) -> Result<String> {
    env::var(key).with_context(|| format!("{key} environment variable must be set"))
}

/// [::] like the Python service, 0.0.0.0 on nodes without IPv6
async fn listen(port: u16) -> Result<TcpListener> {
    match TcpListener::bind(SocketAddr::from((Ipv6Addr::UNSPECIFIED, port))).await {
        Ok(listener) => Ok(listener),
        Err(_) => Ok(TcpListener::bind(SocketAddr::from((Ipv4Addr::UNSPECIFIED, port))).await?),
    }
}

async fn shutdown_signal() {
    let mut terminate = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
        .expect("Failed to listen for SIGTERM");
    tokio::select! {
        _ = tokio::signal::ctrl_c() => {},
        _ = terminate.recv() => {},
    }
}

#[tokio::main]
async fn main() -> Result<()> {
    let service_name = must_map_env("OTEL_SERVICE_NAME")?;
    let otel = telemetry::init()?;
    let flags = flags::Flags::connect();

    let catalog_addr = must_map_env("PRODUCT_CATALOG_ADDR")?;
    let catalog = Endpoint::from_shared(format!("http://{catalog_addr}"))?.connect_lazy();
    let service = Arc::new(Recommendation::new(service_name, catalog, flags));

    // the Python service answers SERVING for every service name, tonic for the empty one and the ones set here
    let (health_reporter, health_service) = tonic_health::server::health_reporter();
    health_reporter.set_serving::<RecommendationServiceServer<Arc<Recommendation>>>().await;

    let port: u16 = must_map_env("RECOMMENDATION_PORT")?.parse().context("RECOMMENDATION_PORT must be a port")?;
    let listener = listen(port).await?;
    info!("Recommendation service started, listening on port {port}");

    Server::builder()
        .add_service(health_service)
        .add_service(RecommendationServiceServer::new(service))
        .serve_with_incoming_shutdown(TcpListenerStream::new(listener), shutdown_signal())
        .await?;

    otel.shutdown();
    Ok(())
}
