# Evaluation: slo_k8_baseline, experiment 1, time factor 10

Run on 2026-12-11, 13:06–14:22 UTC. Results in `oxn.sqlite`, experiment 1, runs 1–8. All 8 runs completed. To regenerate the
numbers and the figure:

```bash
python evaluation/slo_run.py oxn.sqlite --experiment 1   # writes reports/experiment-1/
```

## Read this first: what this run can and cannot show

- **This was a development run, `--time-factor 10`.** The load lasted 7 min instead of 70 min, and every treatment
  window 6 min. `carbon_autoscale` replayed each day over 6 min, made a decision every 15 s and held a band for at
  least 30 s. The SLOF docs say such a run is for finding errors, never for results. The SUE does not run faster:
  a band change took 13–21 s to roll out (`ready_at − applied_at`), which is about half of the shortest hold. In a
  full run, the same rollout would be a small fraction of a 5 min hold. The `[2m]` and `[1m]` rate windows inside
  the PromQL of the responses are not scaled either, so the stored time series are smoothed over a third of the
  window.
- **One repetition per variant**, so there is no measure of the spread between runs. Differences of a few percent,
  especially in energy, are within what a single run cannot resolve.

So the numbers below can be used to check the spec, the treatments and the measurements, and to see effects that are
large enough not to depend on the time factor. They are not results for the thesis.

## Method

Each run is evaluated over the window of its load-stage treatment (`empty_treatment` or `carbon_scaling`, 360–373 s).
That puts static and carbon-aware variants on the same stretch of the load and of the replayed day.

- **SLOs, users' view** (Locust master, target `oxn`): the increase of the request, failure and latency-bucket
  counters over the window. This is the primary view: the counters only grow, and it includes requests that never
  reached the frontend. p95 is interpolated within buckets as `histogram_quantile` does it. The largest finite bucket
  is 10 s, so a p95 of 10 s means "at least 10 s".
- **SLOs, frontend's view** (target `sue`): the same, from the frontend's histogram. Its counters drop when frontend
  pods are replaced, so a step across a drop is left out and the counts are a lower bound.
- **Energy**: Kepler's joules of the SUE. That sum over pods drops when pods are replaced. A dropped 30 s step gets the
  power interpolated from its neighbours. The energy of the measured steps alone is reported next to it.
- **Carbon**: the energy of each step times the intensity of the hour of the replayed day that the step falls into.
  Static runs are weighted with each of the three days, to compare with the carbon-aware run of the same day.

## Results

### SLOs over the treatment window

| recommendation | scaling | requests | success, users | p95, users | ≤ 100 ms, users | success, frontend | p95, frontend | browser tasks failed |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| python | static | 67 498 | 1.0000 | 0.046 s | 99.2 % | 1.0000 | 0.032 s | 0 / 437 |
| python | carbon 2025-04-04 | 41 100 | 0.758 | ≥ 10 s | 53.2 % | 0.844 | 8.2 s | 19 / 303 |
| python | carbon 2025-03-21 | 58 705 | 0.890 | 6.1 s | 79.5 % | 0.946 | 4.0 s | 23 / 325 |
| python | carbon 2025-06-09 | 70 019 | 0.955 | 1.5 s | 86.8 % | 0.980 | 0.69 s | 4 / 424 |
| rust | static | 67 415 | 1.0000 | 0.048 s | 99.6 % | 1.0000 | 0.032 s | 0 / 445 |
| rust | carbon 2025-04-04 | 48 586 | 0.769 | 7.2 s | 62.4 % | 0.808 | 7.1 s | 14 / 302 |
| rust | carbon 2025-03-21 | 55 850 | 0.870 | 6.5 s | 76.9 % | 0.854 | 6.9 s | 25 / 338 |
| rust | carbon 2025-06-09 | 73 426 | 0.937 | 2.1 s | 88.5 % | 0.968 | 0.21 s | 2 / 429 |

The browser tasks are counted over the whole load, from Locust's statistics.

### Energy, carbon and CPU over the treatment window

| recommendation | scaling | energy | of it measured | power | J per successful request | carbon, own day | static on that day | CPU cores |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| python | static | 9.6 kJ | 9.6 kJ | 26.7 W | 0.143 | | | 4.93 |
| python | carbon 2025-04-04 | 8.0 kJ | 4.5 kJ | 20.5 W | 0.256 | 0.83 g | 1.09 g | 3.05 |
| python | carbon 2025-03-21 | 8.1 kJ | 6.2 kJ | 20.7 W | 0.154 | 0.72 g | 0.90 g | 3.55 |
| python | carbon 2025-06-09 | 9.3 kJ | 6.8 kJ | 24.0 W | 0.140 | 0.51 g | 0.48 g | 3.73 |
| rust | static | 8.8 kJ | 8.8 kJ | 24.5 W | 0.131 | | | 4.87 |
| rust | carbon 2025-04-04 | 6.6 kJ | 4.1 kJ | 16.8 W | 0.175 | 0.72 g | 1.01 g | 2.70 |
| rust | carbon 2025-03-21 | 6.8 kJ | 6.3 kJ | 17.4 W | 0.140 | 0.54 g | 0.85 g | 3.75 |
| rust | carbon 2025-06-09 | 7.3 kJ | 5.5 kJ | 18.7 W | 0.106 | 0.37 g | 0.43 g | 3.36 |

### Carbon-aware scaling

| day | band changes | mean rollout (python, rust) | time at 1 replica / 2 / 3 |
|---|---:|---:|---|
| 2025-04-04 | 6 | 17.7 s, 12.7 s | 36 % / 40 % / 24 % |
| 2025-03-21 | 5 | 15.1 s, 21.3 s | 28 % / 16 % / 56 % |
| 2025-06-09 | 2 | 14.9 s, 15.3 s | 0 % / 31 % / 69 % |

The decisions were the same for both recommendation services, as they should be.

`reports/experiment-1/timeseries.png` shows the success ratio, p95 latency and power of every run over its window,
with the band of each day.

## Findings

### 1. Static: both SLOs hold with room to spare

With the shop as the chart runs it, no request failed in the window, p95 stayed below 50 ms and more than 99 % of
requests were faster than 100 ms, in both views. The browser users completed every task. 500 users fit one node with
about 5 CPU cores of the SUE busy.

### 2. Carbon-aware scaling, as configured, breaks both SLOs on every day

The success ratio fell to 0.76–0.96 and p95 rose to 1.5 s to more than 10 s. It is worst on the days that start in
the dirtiest band (04-04, 03-21) and mildest on the clean day (06-09). Two causes are visible in the time series, and
only the second depends on the time factor:

- **The two lower bands cannot carry the load.** In the static runs `product-catalog` alone uses 1.9 cores. The band
  below 450 gCO₂eq/kWh gives it 2 × 500m = 1 core, and the dirtiest band 1 × 250m. The bands apply the same replicas
  and limits to all 13 services, whatever their demand. While in the bottom band, the success ratio drops to
  0.43–0.5 and p95 to at least 10 s. On 06-09, p95 climbs from about 50 ms to 5–9 s as soon as the services move
  from 3 replicas to 2.
- **Every band change rolls all 13 services at once.** Changing the CPU limit replaces the pods, even when scaling
  up. On 06-09 the first decision (3 replicas, 1 CPU) rolled every service at the start of the window, and the success
  ratio needed about 150 s to get back to 1.0. Under time factor 10 a rollout fills up to half of a hold, so this
  effect is exaggerated here. It will not disappear in a full run.

Only the top band (3 × 1 CPU) served the load without errors. Before a full run, the policy needs either resources
per service (`overrides` of the targets, for example `product-catalog` at no less than 2 cores) or bands sized from
the measured demand, and a way to change replicas without rolling the pods where only the count changes.

### 3. The energy and carbon savings of carbon-aware scaling are not meaningful yet

Against the static run weighted with the same day, the carbon-aware runs emitted 14–36 % less carbon, except Python on
06-09 (+6 %). But:

- most of the saving comes from serving fewer requests, not from shifting work to cleaner hours. Per successful
  request, the carbon-aware variants used about as much energy as static or more (up to +79 % on 04-04 with Python). The
  one exception is Rust on 06-09 (−19 %).
- 7–44 % of the energy of the scaled runs is interpolated, because the Kepler sum dropped at 2–6 of its 12–13 steps.
  Without interpolation the energy would be up to 44 % lower, which would wrongly look like a large saving.
- The absolute amounts are below 1 g per run, and there is one run per variant.

### 4. Rust recommendation: −94 % CPU of the service, no effect on the SLOs

In the static runs the Rust service used 0.016 CPU cores instead of 0.243, and Kepler attributed 25 J to it in the
window instead of 455 J, both −94 %. Latency and success were the same as with Python (p95 48 vs 46 ms, which is
within run-to-run noise). The SUE as a whole used 8 % less energy and the same CPU (4.87 vs 4.93 cores), because
`recommendation` is only about 5 % of the SUE's CPU and `product-catalog` dominates. Over the whole load, Locust
counted 83 failures in the Rust static run, 71 of them recommendations for one product. Only 1 fell in the treatment
window, so they happened around the start of the load, after the image swap. That is worth checking against the
service's logs in the next run. Under carbon-aware scaling, Rust did not change the picture: the bands, not the
recommendation service, set the SLOs.

## Problems with the measurements

These affect any run of this spec, not only this one, and should be fixed before the full experiment:

1. **The frontend's SLO responses break when the frontend is scaled.** `slo_latency_frontend_p95` and
   `slo_success_frontend_ratio` have only 2–7 samples in the carbon-aware runs instead of 11 (the others were NaN),
   and p95 was pinned at the 10 s bucket. The cumulative counters drop 8–18 times per window. `sum by (le)` over raw
   counters mixes the counters of pods that come and go. Recording `sum by (le) (increase(...[step]))`, or the
   counters per pod, would make the frontend's view usable. Until then, the users' view is the one to report.
2. **Kepler's SUE energy is not a counter.** `sum(kepler_pod_cpu_joules_total{...})` drops whenever a pod goes away.
   A rate response, `sum(rate(kepler_pod_cpu_joules_total{...}[1m]))` in watts, would avoid the interpolation.
   `energy_kepler_joules_by_container_absolute` and `cpu_seconds_by_component_absolute` have the same problem with
   several replicas. `cpu_cores_by_component` and `cpu_utilization_sue_ratio` are rates and are fine.
3. **The baseline is not one of the bands.** Static runs one replica per service without CPU limits, which none of the
   bands reproduces. A static variant pinned to the top band (3 × 1 CPU) would separate the effect of *scaling* from
   the effect of *the sizes the bands pick*.

## Next steps

1. Fix the policy (per-service resources, or bands from measured demand) and the two responses above.
2. Repeat at time factor 10 to check that the SLOs hold in every band and the frontend's view has all its samples.
3. Then run at time factor 1 with at least 3 repetitions per variant (8 variants × 3 × about 80 min ≈ 32 h).

## Addendum, 2026-12-12: what changed in the spec

The findings above stand for this run. The spec, its values and its SLOs were changed after it:

- **Policy (finding 2).** The single policy is replaced by two, each a separate scaling variant, so the matrix has
  2 × 7 = 14 variants:
  - `carbon_replicas_<day>`: the bands change only the replicas (3 / 2 / 1). Each service keeps a CPU limit of its own,
    set in the Helm values, so a band change adds or removes pods and rolls none.
  - `carbon_limits_<day>`: 1 replica, and CPU limits per service (`overrides`) from the peaks measured here: about 2×,
    1.6× and 1.3× the peak, rounded up to 100m, at least 200m. A band change rolls the pods of the 7 services above
    the floor.
- **Baseline (measurement problem 3).** The 13 scaled services get CPU limits of about 2× their peak in every variant,
  static included. Static is now the bottom band of `carbon_replicas_*` and the top band of `carbon_limits_*`.
- **The frontend's view (measurement problem 1): the cause given above is wrong.** Every frontend pod has series of
  its own (`instance`, `k8s_pod_name`), so `sum by (le)` does not mix them. The frontend pushes its metrics over OTLP
  only every 60 s. That interval is hardcoded in the demo's `Instrumentation.js` and `OTEL_METRIC_EXPORT_INTERVAL`
  does not change it. A pod that lives less than about 2 min has fewer than two samples, so `rate(...[2m])` has no
  value. The interval cannot be changed without rebuilding the frontend image, so it stays. `carbon_replicas_*` no
  longer rolls the frontend, and at time factor 1 its pods live at least 5 min. `slos/shop.yaml` documents this, and
  the users' view stays the primary one.
- **Kepler (measurement problem 2).** The SLOF version now in use computes the energy and carbon costs with the same
  interpolation across drops as `slo_run.py`. `carbon_replicas_*` replaces pods only when it scales down, so far fewer
  steps need it.
- **New response `cpu_cores_by_pod`**, to check whether the replicas of a gRPC service share its load. gRPC clients
  keep one HTTP/2 connection, so extra replicas may get no requests. If they don't, `carbon_replicas_*` changes
  capacity only for the HTTP services: frontend-proxy → frontend.
- **Not done:** readiness probes. The chart accepts only `httpGet` probes, and 9 of the 13 services speak only gRPC.
