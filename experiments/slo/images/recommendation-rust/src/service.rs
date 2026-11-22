//! The RecommendationService, with the logic of recommendation_server.py of demo 3.1.0

use std::collections::HashSet;
use std::sync::Arc;

use opentelemetry::context::FutureExt;
use opentelemetry::global::{self, BoxedTracer};
use opentelemetry::metrics::Counter;
use opentelemetry::propagation::{Extractor, Injector};
use opentelemetry::trace::{SpanKind, Status, TraceContextExt, Tracer, TracerProvider};
use opentelemetry::{Array, Context, KeyValue, StringValue, Value};
use tokio::sync::Mutex;
use tonic::metadata::{KeyRef, MetadataKey, MetadataMap, MetadataValue};
use tonic::transport::Channel;
use tonic::{Request, Response};

use crate::flags::Flags;
use crate::pb::product_catalog_service_client::ProductCatalogServiceClient;
use crate::pb::recommendation_service_server::RecommendationService;
use crate::pb::{Empty, ListRecommendationsRequest, ListRecommendationsResponse};

const MAX_RESPONSES: usize = 5;
const CACHE_FAILURE_FLAG: &str = "recommendationCacheFailure";

/// A product id. Lists hold pointers to shared ids, as Python lists do, so the cache of the leak scenario grows by
/// 8 bytes per entry like the list of the Python service, not by a copy of the id.
type ProductId = Arc<String>;

/// The ids the cache leak scenario keeps, see product_list
///
/// A hit takes the list as it is, as `product_ids = cached_ids` does in Python. A miss builds a new list, as
/// `cached_ids + response_ids` does.
#[derive(Default)]
struct Cache {
    ids: Arc<Vec<ProductId>>,
    first_run_done: bool,
}

pub struct Recommendation {
    catalog: ProductCatalogServiceClient<Channel>,
    flags: Arc<Flags>,
    cache: Mutex<Cache>,
    tracer: BoxedTracer,
    recommendations: Counter<u64>,
}

impl Recommendation {
    pub fn new(service_name: String, catalog: Channel, flags: Arc<Flags>) -> Self {
        // the meter takes a static name, it lives as long as the process anyway
        let meter = global::meter(Box::leak(service_name.clone().into_boxed_str()));
        let recommendations = meter
            .u64_counter("demo.recommendation.requests")
            .with_unit("{recommendation}")
            .with_description("Counts the total number of given recommendations")
            .build();
        Self {
            catalog: ProductCatalogServiceClient::new(catalog),
            flags,
            cache: Mutex::new(Cache::default()),
            tracer: global::tracer_provider().tracer(service_name),
            recommendations,
        }
    }

    async fn list_recommendations(&self, request: ListRecommendationsRequest) -> Result<Vec<String>, tonic::Status> {
        let prod_list = self.get_product_list(&request.product_ids).await?;
        Context::current().span().set_attribute(KeyValue::new("demo.product.recommended.count", prod_list.len() as i64));
        tracing::info!("Receive ListRecommendations for product ids:{prod_list:?}");
        self.recommendations.add(prod_list.len() as u64, &[KeyValue::new("recommendation.type", "catalog")]);
        Ok(prod_list)
    }

    async fn get_product_list(&self, request_product_ids: &[String]) -> Result<Vec<String>, tonic::Status> {
        let cx = Context::current_with_span(self.tracer.start("get_product_list"));
        let result = self.product_list(request_product_ids).with_context(cx.clone()).await;
        if let Err(status) = &result {
            cx.span().set_status(Status::error(status.message().to_owned()));
        }
        cx.span().end();
        result
    }

    async fn product_list(&self, request_product_ids: &[String]) -> Result<Vec<String>, tonic::Status> {
        let cx = Context::current();
        let span = cx.span();

        // The Python service joins the ids and splits them at commas, so with more than one id none of them is
        // filtered out below. Kept for the same recommendations.
        let joined = request_product_ids.concat();
        let request_product_ids: HashSet<&str> = joined.split(',').collect();

        // Feature flag scenario - Cache Leak
        let product_ids = if self.flags.boolean(CACHE_FAILURE_FLAG).await {
            span.set_attribute(KeyValue::new("demo.feature_flag.recommendation_cache", true));
            let miss = {
                let mut cache = self.cache.lock().await;
                let miss = rand::random::<f64>() < 0.5 || !cache.first_run_done;
                cache.first_run_done |= miss;
                miss
            };
            if miss {
                span.set_attribute(KeyValue::new("demo.recommendation.cache_hit", false));
                tracing::info!("get_product_list: cache miss");
                // the lock is not held during the call, the Python service does not serialize requests either
                let response_ids = self.list_products().await?;
                let mut cache = self.cache.lock().await;
                let mut ids = Vec::with_capacity((cache.ids.len() + response_ids.len()) * 5 / 4 + 1);
                ids.extend(cache.ids.iter().cloned());
                ids.extend(response_ids);
                ids.extend_from_within(..ids.len() / 4);
                cache.ids = Arc::new(ids);
                cache.ids.clone()
            } else {
                span.set_attribute(KeyValue::new("demo.recommendation.cache_hit", true));
                tracing::info!("get_product_list: cache hit");
                self.cache.lock().await.ids.clone()
            }
        } else {
            span.set_attribute(KeyValue::new("demo.feature_flag.recommendation_cache", false));
            Arc::new(self.list_products().await?)
        };

        span.set_attribute(KeyValue::new("demo.product.count", product_ids.len() as i64));

        // The products that were not requested, each once
        let filtered_products: Vec<&str> = product_ids
            .iter()
            .map(|id| id.as_str())
            .filter(|id| !request_product_ids.contains(id))
            .collect::<HashSet<_>>()
            .into_iter()
            .collect();
        let num_products = filtered_products.len();
        span.set_attribute(KeyValue::new("demo.product.filtered.count", num_products as i64));
        let num_return = MAX_RESPONSES.min(num_products);

        let prod_list: Vec<String> = rand::seq::index::sample(&mut rand::rng(), num_products, num_return)
            .iter()
            .map(|i| filtered_products[i].to_owned())
            .collect();

        let list = prod_list.iter().cloned().map(StringValue::from).collect::<Vec<_>>();
        span.set_attribute(KeyValue::new("demo.product.filtered.list", Value::Array(Array::String(list))));
        Ok(prod_list)
    }

    /// ListProducts of the product catalog, in a client span as the gRPC instrumentation of Python creates it
    async fn list_products(&self) -> Result<Vec<ProductId>, tonic::Status> {
        let parent = Context::current();
        let span = self
            .tracer
            .span_builder("/oteldemo.ProductCatalogService/ListProducts")
            .with_kind(SpanKind::Client)
            .with_attributes(rpc_attributes("oteldemo.ProductCatalogService", "ListProducts"))
            .start_with_context(&self.tracer, &parent);
        let cx = parent.with_span(span);

        let mut request = Request::new(Empty {});
        global::get_text_map_propagator(|propagator| {
            propagator.inject_context(&cx, &mut MetadataInjector(request.metadata_mut()))
        });
        let result = self.catalog.clone().list_products(request).await;
        end_rpc_span(&cx, result.as_ref().err());
        Ok(result?.into_inner().products.into_iter().map(|product| Arc::new(product.id)).collect())
    }
}

#[tonic::async_trait]
impl RecommendationService for Arc<Recommendation> {
    async fn list_recommendations(
        &self,
        request: Request<ListRecommendationsRequest>,
    ) -> Result<Response<ListRecommendationsResponse>, tonic::Status> {
        let parent = global::get_text_map_propagator(|propagator| propagator.extract(&MetadataExtractor(request.metadata())));
        let span = self
            .tracer
            .span_builder("/oteldemo.RecommendationService/ListRecommendations")
            .with_kind(SpanKind::Server)
            .with_attributes(rpc_attributes("oteldemo.RecommendationService", "ListRecommendations"))
            .start_with_context(&self.tracer, &parent);
        let cx = parent.with_span(span);

        let result = Recommendation::list_recommendations(self, request.into_inner()).with_context(cx.clone()).await;
        end_rpc_span(&cx, result.as_ref().err());
        result.map(|product_ids| Response::new(ListRecommendationsResponse { product_ids }))
    }
}

fn rpc_attributes(service: &'static str, method: &'static str) -> Vec<KeyValue> {
    vec![
        KeyValue::new("rpc.system", "grpc"),
        KeyValue::new("rpc.service", service),
        KeyValue::new("rpc.method", method),
    ]
}

fn end_rpc_span(cx: &Context, error: Option<&tonic::Status>) {
    let span = cx.span();
    match error {
        None => span.set_attribute(KeyValue::new("rpc.grpc.status_code", 0i64)),
        Some(status) => {
            span.set_attribute(KeyValue::new("rpc.grpc.status_code", status.code() as i64));
            span.set_status(Status::error(status.message().to_owned()));
        }
    }
    span.end();
}

struct MetadataExtractor<'a>(&'a MetadataMap);

impl Extractor for MetadataExtractor<'_> {
    fn get(&self, key: &str) -> Option<&str> {
        self.0.get(key).and_then(|value| value.to_str().ok())
    }

    fn keys(&self) -> Vec<&str> {
        self.0
            .keys()
            .map(|key| match key {
                KeyRef::Ascii(key) => key.as_str(),
                KeyRef::Binary(key) => key.as_str(),
            })
            .collect()
    }
}

struct MetadataInjector<'a>(&'a mut MetadataMap);

impl Injector for MetadataInjector<'_> {
    fn set(&mut self, key: &str, value: String) {
        if let (Ok(key), Ok(value)) = (MetadataKey::from_bytes(key.as_bytes()), MetadataValue::try_from(value)) {
            self.0.insert(key, value);
        }
    }
}
