# The recommendation service in Rust, a drop-in image for the recommendation deployment of the OpenTelemetry Demo.
#
# Builds on the platform of the machine and cross-compiles to the target platform, so an image for amd64 nodes builds
# fast on an arm64 Mac: docker buildx build --platform linux/amd64 .

FROM --platform=${BUILDPLATFORM} docker.io/library/rust:1.98.0-trixie AS builder
ARG TARGETARCH

RUN case "${TARGETARCH}" in \
        amd64) echo x86_64 > /rust-arch; echo x86-64 > /gcc-arch ;; \
        arm64) echo aarch64 > /rust-arch; echo aarch64 > /gcc-arch ;; \
        *) echo "Unsupported architecture ${TARGETARCH}" >&2; exit 1 ;; \
    esac && \
    apt-get update && \
    apt-get install --no-install-recommends -y protobuf-compiler libprotobuf-dev && \
    if [ "$(dpkg --print-architecture)" != "${TARGETARCH}" ]; then \
        apt-get install --no-install-recommends -y "gcc-$(cat /gcc-arch)-linux-gnu" "libc6-dev-${TARGETARCH}-cross"; \
    fi && \
    rm -rf /var/lib/apt/lists/* && \
    rustup target add "$(cat /rust-arch)-unknown-linux-gnu"

WORKDIR /app
COPY . .

RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/app/target,id=recommendation-rust-${TARGETARCH} \
    RUST_TARGET="$(cat /rust-arch)-unknown-linux-gnu" && \
    LINKER_VAR="CARGO_TARGET_$(cat /rust-arch | tr a-z A-Z)_UNKNOWN_LINUX_GNU_LINKER" && \
    if [ "$(dpkg --print-architecture)" != "${TARGETARCH}" ]; then \
        export "${LINKER_VAR}=$(cat /rust-arch)-linux-gnu-gcc"; \
    fi && \
    cargo build --release --locked --target "${RUST_TARGET}" && \
    cp "target/${RUST_TARGET}/release/recommendation" /recommendation

FROM gcr.io/distroless/cc-debian13:nonroot

COPY --from=builder /recommendation /app/recommendation

ARG RECOMMENDATION_PORT=8080
EXPOSE ${RECOMMENDATION_PORT}
ENTRYPOINT ["/app/recommendation"]
