//! Feature flags from flagd, as the Python service reads them with OpenFeature

use std::sync::Arc;
use std::time::Duration;

use open_feature::provider::FeatureProvider;
use open_feature::EvaluationContext;
use open_feature_flagd::{FlagdOptions, FlagdProvider};
use opentelemetry::trace::TraceContextExt;
use opentelemetry::{Context, KeyValue};
use tokio::sync::OnceCell;
use tracing::{info, warn};

/// flagd, connected in the background. Until it is reachable every flag has its default, false, as in the Python
/// service, whose evaluations fail to the default as well.
pub struct Flags {
    provider: OnceCell<FlagdProvider>,
}

impl Flags {
    /// Connect to flagd at FLAGD_HOST and FLAGD_PORT, which FlagdOptions reads
    pub fn connect() -> Arc<Self> {
        let flags = Arc::new(Self { provider: OnceCell::new() });
        let connecting = flags.clone();
        tokio::spawn(async move {
            loop {
                match FlagdProvider::new(FlagdOptions::default()).await {
                    Ok(provider) => {
                        let _ = connecting.provider.set(provider);
                        info!("Connected to flagd");
                        return;
                    }
                    Err(e) => {
                        warn!(error = ?e, "flagd is not reachable, retrying in 5 seconds");
                        tokio::time::sleep(Duration::from_secs(5)).await;
                    }
                }
            }
        });
        flags
    }

    /// The value of a boolean flag, false if flagd is not reachable or the evaluation fails
    ///
    /// Adds the event of the OpenTelemetry hook of OpenFeature to the current span, as the TracingHook of the Python
    /// service does.
    pub async fn boolean(&self, key: &str) -> bool {
        let Some(provider) = self.provider.get() else {
            return false;
        };
        match provider.resolve_bool_value(key, &EvaluationContext::default()).await {
            Ok(details) => {
                Context::current().span().add_event(
                    "feature_flag",
                    vec![
                        KeyValue::new("feature_flag.key", key.to_owned()),
                        KeyValue::new("feature_flag.provider_name", "flagd"),
                        KeyValue::new("feature_flag.variant", details.variant.clone().unwrap_or_default()),
                    ],
                );
                details.value
            }
            Err(e) => {
                warn!(flag = key, error = ?e, "Evaluating the flag failed, using false");
                false
            }
        }
    }
}
