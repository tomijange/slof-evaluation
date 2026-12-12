#!/usr/bin/env python3
"""
Evaluate an experiment of experiments/slo/slo_k8_baseline.yml from a SLOF results database

Every run is evaluated over the window of its load-stage treatment (empty_treatment or carbon_scaling), so the static
and the carbon-aware variants cover the same stretch of the load and the replayed day.

    python evaluation/slo_run.py oxn.sqlite                 # the latest experiment in the file
    python evaluation/slo_run.py oxn.sqlite --experiment 1  # a given one

Writes into reports/experiment-<id>/ (ignored by git):
  - summary.csv: one row per run with the SLOs, energy, carbon, CPU and scaling decisions
  - timeseries.png: success ratio, p95 latency and power of the SUE over the treatment window, and the band of the
    carbon-aware scaling
and prints the summary as Markdown tables.

Counters are summed over the positive steps between consecutive samples. For counters that only grow, such as those of
the Locust master, that is their increase. The frontend's histogram drops when frontend pods are replaced: the step
across a drop is left out, so its counts are a lower bound, and the number of drops is reported next to them. Kepler's
joules of the SUE drop the same way, so a dropped step gets the power interpolated from the steps around it, and the
energy of the measured steps alone is reported as well.
"""

import argparse
import csv
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sqlalchemy import func, select

from slof import connect
from slof.models import Experiment, LoadgenStat, MetricSample, Run, Treatment, TreatmentRecord

LOAD_TREATMENTS = ("empty_treatment", "carbon_scaling")
LATENCY_THRESHOLD = 0.1
"""Seconds, the edge of the latency SLO the spec names"""
JOULES_PER_KWH = 3.6e6
COLORS = {"python": "#257de0", "rust": "#f47230"}
"""Categorical slots 1 and 2 of the reference palette of the dataviz method"""


# --- reading ---------------------------------------------------------------------------------------------------------


def samples(engine, run_id: int, response: str) -> pd.DataFrame:
    query = select(MetricSample.timestamp, MetricSample.value, MetricSample.labels).where(
        MetricSample.run_id == run_id, MetricSample.response_name == response
    )
    frame = pd.read_sql(query, engine)
    frame["labels"] = frame["labels"].map(lambda labels: json.loads(labels) if isinstance(labels, str) else labels)
    return frame.sort_values("timestamp")


def in_window(frame: pd.DataFrame, start: float, end: float) -> pd.DataFrame:
    return frame[(frame.timestamp >= start) & (frame.timestamp <= end)]


def series(frame: pd.DataFrame, key: Optional[str] = None) -> Dict[str, pd.DataFrame]:
    """The samples per value of the label key, or all of them under '' without a key"""
    if key is None:
        return {"": frame}
    keys = frame["labels"].map(lambda labels: labels.get(key, ""))
    return {value: part for value, part in frame.groupby(keys)}


# --- counters --------------------------------------------------------------------------------------------------------


def increase(values: pd.Series) -> Tuple[float, int]:
    """Sum of the positive steps of a counter, and the number of steps where it dropped"""
    steps = values.diff().dropna()
    return float(steps[steps > 0].sum()), int((steps < 0).sum())


def counter_increase(frame: pd.DataFrame, start: float, end: float, key: Optional[str] = None) -> Tuple[Dict[str, float], int]:
    """Increase per value of key over [start, end], with the sample just before start as the base"""
    result, drops = {}, 0
    for value, part in series(frame, key).items():
        before = part[part.timestamp < start].tail(1)
        part = pd.concat([before, in_window(part, start, end)])
        result[value], dropped = increase(part["value"])
        drops += dropped
    return result, drops


def quantile_from_buckets(buckets: Dict[str, float], q: float) -> float:
    """Like histogram_quantile: linear within the bucket that holds the quantile"""
    edges = sorted(((math.inf if le == "+Inf" else float(le)), count) for le, count in buckets.items())
    total = edges[-1][1]
    if total <= 0:
        return math.nan
    rank = q * total
    lower_edge, lower_count = 0.0, 0.0
    for edge, count in edges:
        if count >= rank:
            if math.isinf(edge):
                return lower_edge
            return lower_edge + (edge - lower_edge) * (rank - lower_count) / max(count - lower_count, 1e-12)
        lower_edge, lower_count = edge, count
    return math.nan


def share_below(buckets: Dict[str, float], threshold: float) -> float:
    total = buckets.get("+Inf", 0.0)
    matching = [count for le, count in buckets.items() if le != "+Inf" and math.isclose(float(le), threshold)]
    if total <= 0 or not matching:
        return math.nan
    return matching[0] / total


# --- carbon ----------------------------------------------------------------------------------------------------------


def seconds(text: str) -> float:
    units = {"us": 1e-6, "ms": 1e-3, "s": 1, "m": 60, "h": 3600, "d": 86400}
    parts = re.findall(r"(\d+(?:\.\d+)?)(us|ms|s|m|h|d)", text)
    if not parts:
        raise ValueError(f"Not a time string: {text}")
    return sum(float(number) * units[unit] for number, unit in parts)


def read_curve(path: str, value_column: str, start: str, length: str) -> List[Tuple[float, float]]:
    """(seconds into the day, gCO2eq/kWh) of every hour of the replayed day"""
    begin = datetime.fromisoformat(start.replace("Z", "+00:00"))
    end = begin + timedelta(seconds=seconds(length))
    curve = []
    with open(path, newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            at = datetime.fromisoformat(row["Datetime (UTC)"]).replace(tzinfo=timezone.utc)
            if begin <= at < end:
                curve.append(((at - begin).total_seconds(), float(row[value_column])))
    if not curve:
        raise ValueError(f"No intensity in {path} from {start} for {length}")
    return curve


def intensity_at(curve: List[Tuple[float, float]], offset: float) -> float:
    """Step interpolation, like carbon_autoscale's default"""
    value = curve[0][1]
    for at, intensity in curve:
        if at > offset:
            break
        value = intensity
    return value


def energy_steps(energy: pd.DataFrame) -> pd.DataFrame:
    """
    The steps of a joules counter: middle, duration, joules and whether the counter dropped

    Kepler's counter of the SUE is a sum over pods, so it drops when pods are replaced, and the step across a drop says
    nothing about the energy in it. Such a step gets the power interpolated from the steps around it.
    """
    energy = energy.sort_values("timestamp")
    times, values = energy.timestamp.values, energy["value"].values
    steps = pd.DataFrame(
        {
            "middle": (times[1:] + times[:-1]) / 2,
            "seconds": np.diff(times),
            "measured": np.diff(values),
        }
    )
    steps["dropped"] = steps.measured < 0
    power = (steps.measured / steps.seconds).where(~steps.dropped)
    power = power.interpolate(limit_direction="both")
    steps["joules"] = power * steps.seconds
    return steps


def carbon_grams(steps: pd.DataFrame, start: float, replay_over: float, curve: List[Tuple[float, float]]) -> float:
    """Energy of each step times the intensity of the hour of the day its middle replays"""
    offsets = (steps.middle - start) / replay_over * 86400
    intensity = offsets.map(lambda offset: intensity_at(curve, offset))
    return float((steps.joules / JOULES_PER_KWH * intensity).sum())


def resolve(path: str, spec_path: str) -> str:
    for candidate in (path, os.path.join(os.path.dirname(spec_path), path)):
        if os.path.exists(candidate):
            return candidate
    raise FileNotFoundError(f"{path}: download the Electricity Maps export, see the spec")


# --- evaluation ------------------------------------------------------------------------------------------------------


def evaluate(db: str, experiment_id: Optional[int], out: Optional[str]) -> None:
    engine = connect(db, read_only=True)
    with engine.connect() as connection:
        if experiment_id is None:
            experiment_id = connection.execute(select(func.max(Experiment.id))).scalar_one()
        experiment = connection.execute(select(Experiment).where(Experiment.id == experiment_id)).one()
        runs = connection.execute(select(Run).where(Run.experiment_id == experiment_id).order_by(Run.number)).all()
        treatments = connection.execute(
            select(Treatment).join(Run).where(Run.experiment_id == experiment_id, Treatment.name.in_(LOAD_TREATMENTS))
        ).all()
    treatment_of = {treatment.run_id: treatment for treatment in treatments}
    out = out or os.path.join("reports", f"experiment-{experiment_id}")
    os.makedirs(out, exist_ok=True)

    # The replayed days, from the carbon-aware runs, so the static runs can be weighed by each of them
    days: Dict[str, dict] = {}
    for treatment in treatments:
        if treatment.name == "carbon_scaling":
            params = json.loads(treatment.params) if isinstance(treatment.params, str) else treatment.params
            intensity = params["intensity"]
            day = intensity["start"][:10]
            if day not in days:
                days[day] = {
                    "curve": read_curve(
                        resolve(intensity["file"], experiment.spec_path),
                        intensity["value_column"],
                        intensity["start"],
                        intensity["length"],
                    ),
                    "replay_over": seconds(params["replay_over"]),
                }

    rows, timelines = [], {}
    for run in runs:
        factors = json.loads(run.factors) if isinstance(run.factors, str) else run.factors
        row = {"run": run.id, "variant": run.variant, **factors, "status": run.status}
        treatment = treatment_of.get(run.id)
        if run.status != "completed" or treatment is None or treatment.started_at is None:
            rows.append(row)
            continue
        start, end = treatment.started_at, treatment.ended_at
        row["window_s"] = end - start

        # Users' view, Locust master: its counters only grow
        requests, _ = counter_increase(samples(engine, run.id, "slo_requests_users_absolute"), start, end)
        failures, _ = counter_increase(samples(engine, run.id, "slo_failures_users_absolute"), start, end)
        buckets, _ = counter_increase(samples(engine, run.id, "slo_latency_users_buckets_absolute"), start, end, "le")
        row["users_requests"] = requests[""]
        row["users_failures"] = failures[""]
        row["users_success_ratio"] = 1 - failures[""] / requests[""] if requests[""] else math.nan
        row["users_p95_s"] = quantile_from_buckets(buckets, 0.95)
        row["users_share_below_100ms"] = share_below(buckets, LATENCY_THRESHOLD)

        # Frontend's view: its counters drop when frontend pods are replaced
        by_status, status_drops = counter_increase(
            samples(engine, run.id, "slo_requests_frontend_by_status_absolute"), start, end, "http_response_status_code"
        )
        total = sum(by_status.values())
        good = sum(count for code, count in by_status.items() if code[:1] in "23")
        buckets, bucket_drops = counter_increase(
            samples(engine, run.id, "slo_latency_frontend_buckets_absolute"), start, end, "le"
        )
        row["frontend_requests"] = total
        row["frontend_success_ratio"] = good / total if total else math.nan
        row["frontend_p95_s"] = quantile_from_buckets(buckets, 0.95)
        row["frontend_share_below_100ms"] = share_below(buckets, LATENCY_THRESHOLD)
        row["frontend_counter_drops"] = status_drops + bucket_drops

        # Browser users, over the whole load: Locust's own statistics
        with engine.connect() as connection:
            browser = connection.execute(
                select(func.sum(LoadgenStat.requests), func.sum(LoadgenStat.failures)).where(
                    LoadgenStat.run_id == run.id, LoadgenStat.method == "BROWSER"
                )
            ).one()
        row["browser_tasks"], row["browser_failures"] = browser

        # Energy and carbon of the SUE
        energy = samples(engine, run.id, "energy_kepler_joules_sue_absolute")
        before = energy[energy.timestamp < start].tail(1)
        energy_window = pd.concat([before, in_window(energy, start, end)])
        steps = energy_steps(energy_window)
        row["energy_kj"] = steps.joules.sum() / 1000
        row["energy_kj_measured_only"] = steps.measured[~steps.dropped].sum() / 1000
        row["power_w"] = steps.joules.sum() / steps.seconds.sum()
        row["energy_counter_drops"] = int(steps.dropped.sum())
        successful = row["users_requests"] - row["users_failures"]
        row["joules_per_successful_request"] = steps.joules.sum() / successful if successful else math.nan
        if treatment.name == "carbon_scaling":
            params = json.loads(treatment.params) if isinstance(treatment.params, str) else treatment.params
            day = days[params["intensity"]["start"][:10]]
            row["carbon_g"] = carbon_grams(steps, start, day["replay_over"], day["curve"])
        for name, day in days.items():
            row[f"carbon_g_if_{name}"] = carbon_grams(steps, start, day["replay_over"], day["curve"])

        # CPU
        utilization = in_window(samples(engine, run.id, "cpu_utilization_sue_ratio"), start, end)
        row["cpu_utilization"] = utilization["value"].mean()
        row["cpu_cores_sue"] = (
            in_window(samples(engine, run.id, "cpu_cores_by_component"), start, end).groupby("timestamp")["value"].sum().mean()
        )

        # Decisions of carbon_autoscale, per evaluation, for the frontend as all targets share one band
        bands = None
        if treatment.name == "carbon_scaling":
            with engine.connect() as connection:
                records = connection.execute(
                    select(TreatmentRecord.timestamp, TreatmentRecord.data).where(
                        TreatmentRecord.run_id == run.id, TreatmentRecord.treatment_name == "carbon_scaling"
                    )
                ).all()
            decisions = pd.DataFrame(
                [{"timestamp": ts, **(json.loads(data) if isinstance(data, str) else data)} for ts, data in records]
            )
            frontend = decisions[decisions.target == "frontend"].sort_values("timestamp")
            changes = frontend[frontend.change]
            row["band_changes"] = len(changes)
            rollout = (changes.ready_at - changes.applied_at).dropna()
            row["rollout_s_mean"] = rollout.mean() if len(rollout) else math.nan
            held = np.diff(np.append(frontend.timestamp.values, end))
            for replicas in (1, 2, 3):
                row[f"share_at_{replicas}_replicas"] = held[frontend.replicas.values == replicas].sum() / (end - start)
            bands = frontend[["timestamp", "replicas", "intensity"]]

        # Time series for the figure, seconds since the treatment started
        success = samples(engine, run.id, "slo_success_users_ratio")
        p95 = samples(engine, run.id, "slo_latency_users_p95")
        all_steps = energy_steps(energy)
        power = pd.DataFrame({"timestamp": all_steps.middle, "value": all_steps.joules / all_steps.seconds})
        timelines[run.id] = {
            "factors": factors,
            "start": start,
            "end": end,
            "success": success,
            "p95": p95,
            "power": power,
            "bands": bands,
        }
        rows.append(row)

    summary = pd.DataFrame(rows)
    summary.to_csv(os.path.join(out, "summary.csv"), index=False)
    figure(timelines, os.path.join(out, "timeseries.png"), experiment)
    report(summary, experiment, days)
    print(f"\nWrote {os.path.join(out, 'summary.csv')} and {os.path.join(out, 'timeseries.png')}")


# --- output ----------------------------------------------------------------------------------------------------------


def figure(timelines: dict, path: str, experiment) -> None:
    scalings = list(dict.fromkeys(t["factors"]["scaling"] for t in timelines.values()))
    panels = [
        ("success", "Success ratio, users", None),
        ("p95", "p95 latency, users (s)", "log"),
        ("power", "Power of the SUE (W)", None),
        ("bands", "Replicas per service", None),
    ]
    fig, axes = plt.subplots(len(panels), len(scalings), figsize=(4 * len(scalings), 2.6 * len(panels)), sharex=True, sharey="row", squeeze=False)
    for run_id, timeline in timelines.items():
        column = scalings.index(timeline["factors"]["scaling"])
        recommendation = timeline["factors"]["recommendation"]
        for row, (key, _, _) in enumerate(panels):
            axis = axes[row][column]
            data = timeline[key]
            if data is None:
                continue
            if key == "bands":
                if recommendation != "python":
                    continue  # the bands are the same curve for both recommendation services
                x = np.append(data.timestamp.values, timeline["end"]) - timeline["start"]
                y = np.append(data.replicas.values, data.replicas.values[-1])
                axis.step(x, y, where="post", color="#666666", linewidth=2)
                continue
            data = data[(data.timestamp >= timeline["start"] - 60) & (data.timestamp <= timeline["end"] + 60)]
            axis.plot(data.timestamp - timeline["start"], data["value"], color=COLORS.get(recommendation), linewidth=2, label=recommendation)
    for column, scaling in enumerate(scalings):
        axes[0][column].set_title(scaling, fontsize=10)
        axes[-1][column].set_xlabel("s since the treatment started")
    for row, (key, label, scale) in enumerate(panels):
        axes[row][0].set_ylabel(label, fontsize=9)
        if scale:
            axes[row][0].set_yscale(scale)
        if key == "bands":
            axes[row][0].set_yticks([1, 2, 3])
            axes[row][0].set_ylim(0.5, 3.5)
    for axis in axes.flat:
        axis.grid(color="#e5e5e5", linewidth=0.8)
        axis.spines[["top", "right"]].set_visible(False)
        axis.tick_params(labelsize=8)
    axes[0][-1].legend(frameon=False, fontsize=8, loc="lower right")
    fig.suptitle(
        f"Experiment {experiment.id}, {os.path.basename(experiment.spec_path)}, time factor {experiment.time_factor:g}",
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def report(summary: pd.DataFrame, experiment, days: dict) -> None:
    def table(columns: Dict[str, str], formats: Dict[str, str]) -> str:
        present = {column: title for column, title in columns.items() if column in summary}
        lines = ["| " + " | ".join(present.values()) + " |", "|" + "---|" * len(present)]
        for _, row in summary.iterrows():
            cells = []
            for column in present:
                value = row[column]
                if isinstance(value, float) and math.isnan(value):
                    cells.append("")
                elif isinstance(value, str):
                    cells.append(value)
                else:
                    cells.append(format(value, formats.get(column, "")))
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines)

    print(f"# Experiment {experiment.id}: {experiment.spec_path}, time factor {experiment.time_factor:g}\n")
    print("## SLOs over the treatment window\n")
    print(
        table(
            {
                "recommendation": "recommendation",
                "scaling": "scaling",
                "users_requests": "requests",
                "users_success_ratio": "success, users",
                "users_p95_s": "p95 s, users",
                "users_share_below_100ms": "≤100ms, users",
                "frontend_success_ratio": "success, frontend",
                "frontend_p95_s": "p95 s, frontend",
                "frontend_counter_drops": "frontend drops",
                "browser_failures": "browser failures",
                "browser_tasks": "browser tasks",
            },
            {
                "users_requests": ".0f",
                "users_success_ratio": ".4f",
                "users_p95_s": ".3f",
                "users_share_below_100ms": ".3f",
                "frontend_success_ratio": ".4f",
                "frontend_p95_s": ".3f",
                "frontend_counter_drops": ".0f",
                "browser_failures": ".0f",
                "browser_tasks": ".0f",
            },
        )
    )
    print("\n## Energy, carbon and CPU over the treatment window\n")
    columns = {
        "recommendation": "recommendation",
        "scaling": "scaling",
        "energy_kj": "energy kJ",
        "energy_kj_measured_only": "kJ without dropped steps",
        "power_w": "power W",
        "joules_per_successful_request": "J per good request",
        "energy_counter_drops": "energy drops",
        "carbon_g": "carbon g, own day",
    }
    columns.update({f"carbon_g_if_{day}": f"carbon g, {day}" for day in days})
    columns.update({"cpu_utilization": "CPU share of node", "cpu_cores_sue": "CPU cores"})
    formats = {column: ".2f" for column in columns}
    formats.update(
        {
            "energy_kj": ".1f",
            "energy_kj_measured_only": ".1f",
            "power_w": ".1f",
            "joules_per_successful_request": ".3f",
            "energy_counter_drops": ".0f",
            "cpu_utilization": ".3f",
            "cpu_cores_sue": ".2f",
        }
    )
    print(table(columns, formats))
    print("\n## Carbon-aware scaling\n")
    print(
        table(
            {
                "recommendation": "recommendation",
                "scaling": "scaling",
                "band_changes": "band changes",
                "rollout_s_mean": "rollout s",
                "share_at_1_replicas": "at 1 replica",
                "share_at_2_replicas": "at 2",
                "share_at_3_replicas": "at 3",
            },
            {
                "band_changes": ".0f",
                "rollout_s_mean": ".1f",
                "share_at_1_replicas": ".2f",
                "share_at_2_replicas": ".2f",
                "share_at_3_replicas": ".2f",
            },
        )
    )
    if experiment.time_factor != 1:
        print(
            f"\nTime factor {experiment.time_factor:g}: a development run, not comparable to a full run. Rollouts take "
            "as long as in a full run and fill a larger share of the window."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("db", nargs="?", default="oxn.sqlite", help="SLOF results database, default oxn.sqlite")
    parser.add_argument("--experiment", type=int, help="Experiment id, default the latest")
    parser.add_argument("--out", help="Output folder, default reports/experiment-<id>")
    arguments = parser.parse_args()
    evaluate(arguments.db, arguments.experiment, arguments.out)


if __name__ == "__main__":
    main()
