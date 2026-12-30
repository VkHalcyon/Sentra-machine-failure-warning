#!/usr/bin/env python3
"""
SENTRA - Industrial Machine Failure Warning System
Zero dependencies. Python 3 standard library only.

Run:  python server.py        -> http://localhost:8000
Port: PORT=8010 python server.py   (Windows PowerShell: $env:PORT=8010; python server.py)

Architecture
------------
- Detection engine: pure functions (analyze_readings, sensor_status, ...)
  so they can be unit-tested without starting the server.
- Simulator: background thread ticking every 2 seconds. Each machine
  random-walks around its baseline. An injected fault progressively
  degrades the relevant sensors; maintenance resets it.
- HTTP API + static frontend served by http.server (threaded).
"""
import json
import math
import os
import random
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TICK_SECONDS = 2.0
HISTORY_MAX = 120  # 120 points * 2s = 4 minutes of history

SENSOR_KEYS = [
    "vibration_mm_s", "bearing_temp_c", "motor_current_a", "pressure_bar",
    "rpm", "acoustic_db", "oil_quality_pct", "load_pct",
]

SENSOR_META = {
    "vibration_mm_s":  {"label": "Vibration",      "unit": "mm/s", "decimals": 2},
    "bearing_temp_c":  {"label": "Bearing Temp",   "unit": "°C",   "decimals": 1},
    "motor_current_a": {"label": "Motor Current",  "unit": "A",    "decimals": 1},
    "pressure_bar":    {"label": "Pressure",       "unit": "bar",  "decimals": 2},
    "rpm":             {"label": "Speed",          "unit": "rpm",  "decimals": 0},
    "acoustic_db":     {"label": "Acoustic Noise", "unit": "dB",   "decimals": 1},
    "oil_quality_pct": {"label": "Oil Quality",    "unit": "%",    "decimals": 0},
    "load_pct":        {"label": "Load",           "unit": "%",    "decimals": 0},
}

# id, name, type, baseline readings, typical sigma (for z-scores / walk)
MACHINE_DEFS = [
    ("M-01", "Induction Motor", "Rotating Machine",
     dict(vibration_mm_s=1.6, bearing_temp_c=58, motor_current_a=42, pressure_bar=2.1,
          rpm=1480, acoustic_db=68, oil_quality_pct=92, load_pct=64)),
    ("P-02", "Centrifugal Pump", "Pressure System",
     dict(vibration_mm_s=1.9, bearing_temp_c=55, motor_current_a=31, pressure_bar=6.4,
          rpm=2900, acoustic_db=70, oil_quality_pct=90, load_pct=71)),
    ("C-03", "Air Compressor", "Pressure System",
     dict(vibration_mm_s=2.0, bearing_temp_c=62, motor_current_a=58, pressure_bar=7.2,
          rpm=1450, acoustic_db=74, oil_quality_pct=88, load_pct=76)),
    ("S-04", "CNC Spindle", "Rotating Machine",
     dict(vibration_mm_s=1.1, bearing_temp_c=49, motor_current_a=18, pressure_bar=1.4,
          rpm=8200, acoustic_db=64, oil_quality_pct=95, load_pct=52)),
    ("V-05", "Conveyor Drive", "Rotating Machine",
     dict(vibration_mm_s=1.8, bearing_temp_c=52, motor_current_a=24, pressure_bar=1.0,
          rpm=960, acoustic_db=66, oil_quality_pct=89, load_pct=58)),
    ("G-06", "Gearbox", "Rotating Machine",
     dict(vibration_mm_s=1.7, bearing_temp_c=60, motor_current_a=36, pressure_bar=1.8,
          rpm=720, acoustic_db=69, oil_quality_pct=91, load_pct=66)),
]

SIGMA = dict(vibration_mm_s=0.45, bearing_temp_c=4.0, motor_current_a=3.0,
             pressure_bar=0.35, rpm=60.0, acoustic_db=2.5,
             oil_quality_pct=3.0, load_pct=5.0)

FAULTS = ["normal", "bearing_wear", "misalignment", "overheating",
          "overload", "lubrication", "pressure_anomaly"]

# How each fault pushes sensors, per tick at full strength (scaled by severity ramp).
FAULT_EFFECTS = {
    "bearing_wear":     dict(vibration_mm_s=+0.27, bearing_temp_c=+1.45, acoustic_db=+0.95,
                             motor_current_a=+0.42, oil_quality_pct=-0.6),
    "misalignment":     dict(vibration_mm_s=+0.34, bearing_temp_c=+0.6, motor_current_a=+0.95,
                             acoustic_db=+0.42),
    "overheating":      dict(bearing_temp_c=+2.3, motor_current_a=+1.1, vibration_mm_s=+0.09,
                             oil_quality_pct=-0.42),
    "overload":         dict(motor_current_a=+1.7, load_pct=+2.4, bearing_temp_c=+1.35,
                             vibration_mm_s=+0.12),
    "lubrication":      dict(oil_quality_pct=-2.7, bearing_temp_c=+1.6, vibration_mm_s=+0.19,
                             acoustic_db=+0.6),
    "pressure_anomaly": dict(pressure_bar=-0.27, vibration_mm_s=+0.22, acoustic_db=+0.85,
                             motor_current_a=-0.34),
}

# Hard physical clamps so the simulator never produces nonsense.
CLAMPS = dict(vibration_mm_s=(0.2, 14.0), bearing_temp_c=(25.0, 125.0),
              motor_current_a=(2.0, 140.0), pressure_bar=(0.2, 14.0),
              rpm=(100.0, 12000.0), acoustic_db=(45.0, 105.0),
              oil_quality_pct=(5.0, 100.0), load_pct=(5.0, 125.0))


def sigma_for(key, baseline):
    """Noise/z-score sigma scaled to the machine (a 1-bar line varies less than 7-bar)."""
    if key == "pressure_bar":
        return 0.05 * baseline[key] + 0.02
    if key == "rpm":
        return 0.008 * baseline[key] + 4
    if key == "motor_current_a":
        return 0.035 * baseline[key] + 0.4
    return SIGMA[key]


def clamp(key, value):
    lo, hi = CLAMPS[key]
    return max(lo, min(hi, value))


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# Detection engine (pure functions - unit tested in tests/test_engine.py)
# --------------------------------------------------------------------------

def vibration_zone(v):
    """ISO 10816-3 Class II zones. Returns (zone_name, penalty 0..1)."""
    if v < 2.3:
        return "good", max(0.0, v / 2.3) * 0.08
    if v < 4.5:
        return "acceptable", 0.15 + (v - 2.3) / 2.2 * 0.25
    if v < 7.1:
        return "alert", 0.45 + (v - 4.5) / 2.6 * 0.30
    return "danger", min(1.0, 0.80 + (v - 7.1) / 4.0 * 0.20)


def _band(value, warn, danger, invert=False):
    """Penalty 0..1 for a sensor against warn/danger thresholds."""
    if invert:  # low is bad (oil quality)
        if value >= warn:
            return 0.0
        if value >= danger:
            return 0.15 + (warn - value) / max(1e-9, warn - danger) * 0.35
        return min(1.0, 0.60 + (danger - value) / max(1e-9, danger) * 0.40)
    if value <= warn:
        return 0.0
    if value <= danger:
        return 0.15 + (value - warn) / max(1e-9, danger - warn) * 0.35
    return min(1.0, 0.60 + (value - danger) / max(1e-9, danger) * 0.40)


def sensor_penalties(r, baseline):
    """Per-sensor penalty 0..1 (0 = perfectly healthy)."""
    cur_dev = (r["motor_current_a"] - baseline["motor_current_a"]) / baseline["motor_current_a"]
    pres_dev = abs(r["pressure_bar"] - baseline["pressure_bar"]) / max(0.5, baseline["pressure_bar"])
    rpm_dev = abs(r["rpm"] - baseline["rpm"]) / baseline["rpm"]
    return {
        "vibration_mm_s": vibration_zone(r["vibration_mm_s"])[1],
        "bearing_temp_c": _band(r["bearing_temp_c"], 80, 90),
        # current: +15% warn, +35% danger (also catches drops below -25%)
        "motor_current_a": _band(cur_dev, 0.15, 0.35) if cur_dev >= 0 else _band(-cur_dev, 0.25, 0.45),
        "pressure_bar": _band(pres_dev, 0.15, 0.35),
        "rpm": _band(rpm_dev, 0.06, 0.15),
        "acoustic_db": _band(r["acoustic_db"], 80, 90),
        "oil_quality_pct": _band(r["oil_quality_pct"], 60, 35, invert=True),
        "load_pct": _band(r["load_pct"], 90, 105),
    }


def sensor_status(penalty):
    if penalty < 0.15:
        return "NORMAL"
    if penalty < 0.40:
        return "WATCH"
    if penalty < 0.65:
        return "WARNING"
    return "CRITICAL"


def z_scores(r, baseline):
    return {k: round((r[k] - baseline[k]) / sigma_for(k, baseline), 2) for k in SENSOR_KEYS}


def ewma(values, alpha=0.3):
    if not values:
        return None
    out = values[0]
    for v in values[1:]:
        out = alpha * v + (1 - alpha) * out
    return out


def rate_of_change(values):
    """Per-tick slope from first vs last third of the series (robust-ish)."""
    n = len(values)
    if n < 6:
        return 0.0
    third = max(1, n // 3)
    first = sum(values[:third]) / third
    last = sum(values[-third:]) / third
    return (last - first) / max(1, n - third)


def _up(r, b, key, pct):
    return r[key] >= b[key] * (1 + pct)


def diagnose(r, baseline, pen):
    """Multi-sensor correlation rules. Returns (diagnosis, confidence, evidence)."""
    b = baseline
    vib, temp, cur = r["vibration_mm_s"], r["bearing_temp_c"], r["motor_current_a"]
    pres, aco, oil, load = r["pressure_bar"], r["acoustic_db"], r["oil_quality_pct"], r["load_pct"]
    zone = vibration_zone(vib)[0]
    evidence = []

    if vib >= 2.3:
        evidence.append(f"Vibration {vib:.2f} mm/s is in ISO 10816 '{zone}' zone "
                        f"(baseline {b['vibration_mm_s']:.1f} mm/s)")
    if temp >= 72:
        evidence.append(f"Bearing temperature {temp:.1f}°C (alert 80°C, danger 90°C, "
                        f"baseline {b['bearing_temp_c']:.0f}°C)")
    cur_pct = (cur - b["motor_current_a"]) / b["motor_current_a"] * 100
    if abs(cur_pct) >= 12:
        evidence.append(f"Motor current {cur:.1f} A is {cur_pct:+.0f}% vs baseline "
                        f"{b['motor_current_a']:.0f} A")
    pres_pct = (pres - b["pressure_bar"]) / max(0.5, b["pressure_bar"]) * 100
    if abs(pres_pct) >= 12:
        evidence.append(f"Pressure {pres:.2f} bar is {pres_pct:+.0f}% vs baseline "
                        f"{b['pressure_bar']:.1f} bar")
    if aco >= 76:
        evidence.append(f"Acoustic noise {aco:.1f} dB (baseline {b['acoustic_db']:.0f} dB) "
                        f"suggests friction / impact")
    if oil <= 70:
        evidence.append(f"Oil quality {oil:.0f}% is degraded (healthy > 80%)")
    if load >= 88:
        evidence.append(f"Load {load:.0f}% is near/above rated capacity")

    vib_up = vib >= 3.2 or vib >= b["vibration_mm_s"] * 1.8
    temp_up = temp >= 76
    aco_up = aco >= b["acoustic_db"] + 7
    cur_up = cur >= b["motor_current_a"] * 1.15
    oil_down = oil <= 50  # defining signal: oil must be badly degraded, not just aged
    pres_bad = abs(pres_pct) >= 18
    load_up = load >= 90

    # Score each candidate diagnosis by how many of its signature signals fire.
    candidates = {
        "lubrication_failure": [oil_down, temp_up, vib_up],
        "bearing_wear": [vib_up, temp_up, aco_up],
        "pressure_anomaly": [pres_bad, vib_up, aco_up],
        "overload": [cur_up, load_up, temp_up],
        "overheating": [temp >= 84, cur_up],
        "misalignment": [vib_up, cur_up, not temp_up],
    }
    # Lubrication / pressure need their defining signal, not just any two.
    if not oil_down:
        candidates["lubrication_failure"] = [False]
    if not pres_bad:
        candidates["pressure_anomaly"] = [False]
    if load_up and cur_up:
        candidates["overload"] = [cur_up, load_up, temp_up]
    else:
        candidates["overload"] = [False]

    # Tie-breakers: collapsed oil (<=35%) is decisive for lubrication;
    # very loud acoustics point at bearing damage.
    bonus = {"lubrication_failure": 1.0 if oil <= 35 else 0.0,
             "bearing_wear": 0.5 if aco >= b["acoustic_db"] + 15 else 0.0}
    best, best_hits, best_score = "normal", 0, 0.0
    for name, signals in candidates.items():
        hits = sum(1 for s in signals if s)
        score = hits + bonus.get(name, 0.0)
        if hits >= 2 and score > best_score:
            best, best_hits, best_score = name, hits, score

    if best == "normal":
        # Single strong signal still deserves a named watch diagnosis.
        if vib >= 4.5:
            return "misalignment", 0.55, evidence
        if temp >= 84:
            return "overheating", 0.55, evidence
        return "normal", 0.92, evidence
    confidence = round(min(0.97, 0.55 + 0.15 * best_hits), 2)
    return best, confidence, evidence


ACTIONS = {
    "normal": "No action. Continue routine monitoring.",
    "bearing_wear": "Schedule bearing inspection/replacement at next stop. "
                    "Check lubrication and listen for grinding; order spare bearing now.",
    "misalignment": "Check shaft/coupling alignment and soft-foot. Re-align before "
                    "vibration damages bearings and seals.",
    "overheating": "Check cooling airflow/fan, vents and ambient temperature. "
                   "Reduce load if temperature keeps rising; inspect windings.",
    "overload": "Reduce mechanical load / check for jam or blockage. Verify motor "
                "is not running above rated current.",
    "lubrication_failure": "Change oil and filter now. Inspect for metal particles; "
                           "check oil level and lubrication lines.",
    "pressure_anomaly": "Check suction line, valves and seals for cavitation/leak. "
                        "Verify pressure relief and downstream blockage.",
}

DIAGNOSIS_LABELS = {
    "normal": "Normal Operation",
    "bearing_wear": "Bearing Wear",
    "misalignment": "Shaft Misalignment",
    "overheating": "Overheating",
    "overload": "Mechanical Overload",
    "lubrication_failure": "Lubrication Failure",
    "pressure_anomaly": "Pressure Anomaly / Cavitation",
}


def estimate_rul(health, diagnosis, vib_slope, temp_slope):
    """Rough remaining-useful-life in hours. Healthy -> >720 (30 days)."""
    if diagnosis == "normal" and health >= 85:
        return 720
    # Base life from health, shortened by how fast things are degrading.
    base = max(2.0, (health / 100.0) ** 2 * 720)
    degradation = max(0.0, vib_slope) * 400 + max(0.0, temp_slope) * 60
    rul = base / (1.0 + degradation)
    return int(max(1, min(720, round(rul))))


def analyze_readings(readings, baseline, history=None):
    """Full analysis for one machine. Pure function (history optional)."""
    r = {k: float(readings[k]) for k in SENSOR_KEYS}
    pen = sensor_penalties(r, baseline)
    weights = dict(vibration_mm_s=0.24, bearing_temp_c=0.20, motor_current_a=0.13,
                   pressure_bar=0.10, rpm=0.04, acoustic_db=0.10,
                   oil_quality_pct=0.11, load_pct=0.08)
    weighted = sum(pen[k] * weights[k] for k in SENSOR_KEYS)
    worst = max(pen.values())
    # Health blends average condition with the single worst sensor, so one
    # dangerous reading cannot hide behind seven healthy ones.
    health = round(max(0.0, min(100.0, 100 * (1 - (0.55 * weighted + 0.45 * worst)))))
    risk = round(max(0.0, min(99.0, 100 - health + (8 if worst >= 0.65 else 0))))

    if health >= 85 and worst < 0.40:
        severity = "NORMAL"
    elif health >= 70 and worst < 0.65:
        severity = "WATCH"
    elif health >= 45:
        severity = "WARNING"
    else:
        severity = "CRITICAL"
    if worst >= 0.85 and severity in ("NORMAL", "WATCH"):
        severity = "WARNING"

    diagnosis, confidence, evidence = diagnose(r, baseline, pen)
    if severity == "NORMAL" and diagnosis != "normal" and health >= 88:
        diagnosis, confidence = "normal", 0.9

    vib_slope = temp_slope = 0.0
    trend = {}
    if history and len(history) >= 6:
        for key in ("vibration_mm_s", "bearing_temp_c", "motor_current_a"):
            series = [h[key] for h in history]
            trend[key] = {"ewma": round(ewma(series), 3),
                          "slope_per_tick": round(rate_of_change(series), 4)}
        vib_slope = rate_of_change([h["vibration_mm_s"] for h in history])
        temp_slope = rate_of_change([h["bearing_temp_c"] for h in history])
        if vib_slope > 0.03:
            evidence.append(f"Vibration trend rising (+{vib_slope:.3f} mm/s per reading, EWMA "
                            f"{trend['vibration_mm_s']['ewma']:.2f} mm/s)")
        if temp_slope > 0.15:
            evidence.append(f"Temperature trend rising (+{temp_slope:.2f}°C per reading)")

    if not evidence:
        evidence.append("All sensors within normal bands vs baseline.")

    return {
        "health_score": int(health),
        "risk_pct": int(risk),
        "severity": severity,
        "diagnosis": diagnosis,
        "diagnosis_label": DIAGNOSIS_LABELS[diagnosis],
        "confidence": confidence,
        "evidence": evidence,
        "recommended_action": ACTIONS[diagnosis],
        "rul_hours": estimate_rul(health, diagnosis, vib_slope, temp_slope),
        "vibration_zone": vibration_zone(r["vibration_mm_s"])[0],
        "sensor_statuses": {k: sensor_status(pen[k]) for k in SENSOR_KEYS},
        "sensor_penalties": {k: round(pen[k], 3) for k in SENSOR_KEYS},
        "z_scores": z_scores(r, baseline),
        "trend": trend,
    }


def validate_readings(payload):
    """Returns (readings, error). Accepts flat sensor dict."""
    if not isinstance(payload, dict):
        return None, "Body must be a JSON object with sensor values."
    readings = {}
    for key in SENSOR_KEYS:
        if key not in payload:
            return None, f"Missing sensor value: {key}"
        try:
            value = float(payload[key])
        except (TypeError, ValueError):
            return None, f"Sensor {key} must be a number."
        if math.isnan(value) or math.isinf(value):
            return None, f"Sensor {key} must be a finite number."
        lo, hi = CLAMPS[key]
        # Allow a little headroom beyond simulator clamps for manual tests.
        if value < lo * 0.2 or value > hi * 1.6:
            return None, f"Sensor {key}={value} is outside plausible range."
        readings[key] = value
    return readings, None


# --------------------------------------------------------------------------
# Simulator state
# --------------------------------------------------------------------------

class Machine:
    def __init__(self, mid, name, mtype, baseline):
        self.id, self.name, self.type = mid, name, mtype
        self.baseline = dict(baseline)
        self.readings = dict(baseline)
        self.fault = "normal"
        self.fault_age = 0          # ticks since fault injected
        self.fault_strength = 1.0   # seeded story uses a gentler ramp
        self.history = []
        self.analysis = analyze_readings(self.readings, self.baseline)
        self.prev_severity = "NORMAL"

    def tick(self, rng):
        self.fault_age += 1
        ramp = min(1.0, self.fault_age / 6.0)  # fault reaches full strength ~12s
        effects = FAULT_EFFECTS.get(self.fault, {})
        for key in SENSOR_KEYS:
            base = self.baseline[key]
            # Mean-reversion toward baseline (weak when a fault is pushing away)
            pull = 0.04 if self.fault == "normal" else 0.008
            noise = rng.gauss(0, sigma_for(key, self.baseline) * 0.16)
            value = self.readings[key] + (base - self.readings[key]) * pull + noise
            if key in effects:
                value += effects[key] * ramp * self.fault_strength
            self.readings[key] = clamp(key, value)
        # Pressure anomaly also makes pressure unstable, not just low.
        if self.fault == "pressure_anomaly":
            self.readings["pressure_bar"] = clamp(
                "pressure_bar", self.readings["pressure_bar"] + rng.gauss(0, 0.22))
        self.history.append({"t": now_iso(),
                             **{k: round(self.readings[k], 3) for k in SENSOR_KEYS}})
        self.history = self.history[-HISTORY_MAX:]
        self.analysis = analyze_readings(self.readings, self.baseline, self.history)

    def public(self, with_history=False):
        out = {
            "id": self.id, "name": self.name, "type": self.type,
            "fault": self.fault,
            "baseline": self.baseline,
            "readings": {k: round(self.readings[k], SENSOR_META[k]["decimals"] + 1)
                         for k in SENSOR_KEYS},
            "analysis": self.analysis,
            "updated_at": now_iso(),
        }
        if with_history:
            out["history"] = self.history[-60:]
        return out


class Plant:
    def __init__(self):
        self.lock = threading.Lock()
        self.rng = random.Random(20261230)
        self.machines = {d[0]: Machine(*d) for d in MACHINE_DEFS}
        self.alerts = []
        self._alert_seq = 0
        self._seed_story()

    def _seed_story(self):
        """Pump P-02 starts with early bearing wear so first load has a story."""
        pump = self.machines["P-02"]
        pump.fault = "bearing_wear"
        pump.fault_age = 10
        pump.fault_strength = 0.22  # early warning story, not a fast burn to CRITICAL
        pump.readings.update(vibration_mm_s=3.6, bearing_temp_c=74.0,
                             acoustic_db=79.0, motor_current_a=34.5,
                             oil_quality_pct=78.0)
        # Back-fill a rising history so charts/trends look real immediately.
        for i in range(40):
            f = i / 39.0
            point = dict(pump.baseline)
            point.update(
                vibration_mm_s=1.9 + f * 1.7 + self.rng.gauss(0, 0.08),
                bearing_temp_c=55 + f * 19 + self.rng.gauss(0, 0.6),
                acoustic_db=70 + f * 9 + self.rng.gauss(0, 0.5),
                motor_current_a=31 + f * 3.5 + self.rng.gauss(0, 0.4),
                oil_quality_pct=90 - f * 12 + self.rng.gauss(0, 0.5),
            )
            pump.history.append({"t": now_iso(),
                                 **{k: round(point[k], 3) for k in SENSOR_KEYS}})
        pump.analysis = analyze_readings(pump.readings, pump.baseline, pump.history)
        pump.prev_severity = pump.analysis["severity"]
        for m in self.machines.values():
            if m.id == "P-02":
                continue
            for _ in range(40):
                point = {k: clamp(k, m.baseline[k] + self.rng.gauss(0, sigma_for(k, m.baseline) * 0.35))
                         for k in SENSOR_KEYS}
                m.history.append({"t": now_iso(),
                                  **{k: round(point[k], 3) for k in SENSOR_KEYS}})
            m.readings = {k: m.history[-1][k] for k in SENSOR_KEYS}
            m.analysis = analyze_readings(m.readings, m.baseline, m.history)
            m.prev_severity = m.analysis["severity"]

    def tick_all(self):
        with self.lock:
            for m in self.machines.values():
                m.tick(self.rng)
                self._maybe_alert(m)

    def _maybe_alert(self, m):
        sev = m.analysis["severity"]
        order = {"NORMAL": 0, "WATCH": 1, "WARNING": 2, "CRITICAL": 3}
        escalated = order[sev] > order[m.prev_severity] and order[sev] >= 2
        m.prev_severity = sev
        if not escalated:
            return
        diag = m.analysis["diagnosis"]
        for a in self.alerts:
            if (a["machine_id"] == m.id and a["diagnosis"] == diag
                    and not a["acknowledged"] and a["severity"] == sev):
                return  # dedupe while active
        self._alert_seq += 1
        self.alerts.insert(0, {
            "id": self._alert_seq,
            "machine_id": m.id,
            "machine_name": f"{m.name} {m.id}",
            "severity": sev,
            "diagnosis": diag,
            "diagnosis_label": m.analysis["diagnosis_label"],
            "health_score": m.analysis["health_score"],
            "message": (f"{m.name} {m.id}: {m.analysis['diagnosis_label']} suspected "
                        f"(health {m.analysis['health_score']}/100, "
                        f"confidence {int(m.analysis['confidence'] * 100)}%). "
                        f"{m.analysis['recommended_action']}"),
            "created_at": now_iso(),
            "acknowledged": False,
        })
        self.alerts = self.alerts[:100]

    def set_scenario(self, machine_id, fault):
        with self.lock:
            m = self.machines.get(machine_id)
            if m is None or fault not in FAULTS:
                return None
            m.fault = fault
            m.fault_age = 0
            m.fault_strength = 1.0
            return m

    def maintenance(self, machine_id):
        with self.lock:
            m = self.machines.get(machine_id)
            if m is None:
                return None
            m.fault = "normal"
            m.fault_age = 0
            m.readings = dict(m.baseline)
            m.readings["oil_quality_pct"] = 97.0  # fresh oil after service
            m.analysis = analyze_readings(m.readings, m.baseline, m.history)
            m.prev_severity = m.analysis["severity"]
            for a in self.alerts:
                if a["machine_id"] == machine_id:
                    a["acknowledged"] = True
            return m

    def report(self):
        with self.lock:
            counts = {"NORMAL": 0, "WATCH": 0, "WARNING": 0, "CRITICAL": 0}
            for m in self.machines.values():
                counts[m.analysis["severity"]] += 1
            worst = min(self.machines.values(), key=lambda m: m.analysis["health_score"])
            avg = round(sum(m.analysis["health_score"] for m in self.machines.values())
                        / len(self.machines), 1)
            return {
                "generated_at": now_iso(),
                "machine_count": len(self.machines),
                "counts_by_severity": counts,
                "avg_health": avg,
                "machines_at_risk": counts["WARNING"] + counts["CRITICAL"],
                "active_alerts": sum(1 for a in self.alerts if not a["acknowledged"]),
                "worst_machine": {"id": worst.id, "name": worst.name,
                                  "health_score": worst.analysis["health_score"],
                                  "severity": worst.analysis["severity"],
                                  "diagnosis_label": worst.analysis["diagnosis_label"]},
            }


PLANT = Plant()


def simulator_loop():
    while True:
        time.sleep(TICK_SECONDS)
        try:
            PLANT.tick_all()
        except Exception as exc:  # simulator must never kill the server
            print(f"[simulator] tick error: {exc}")


# --------------------------------------------------------------------------
# HTTP layer
# --------------------------------------------------------------------------

CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "application/javascript; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


class Handler(BaseHTTPRequestHandler):
    server_version = "SENTRA/1.0"

    def log_message(self, fmt, *args):  # keep console clean
        pass

    def _json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 65536:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            return self._json(200, {"status": "ok", "service": "SENTRA",
                                    "machines": len(PLANT.machines), "time": now_iso()})
        if path == "/api/machines":
            with PLANT.lock:
                return self._json(200, {"machines": [m.public() for m in PLANT.machines.values()],
                                        "sensor_meta": SENSOR_META, "time": now_iso()})
        if path.startswith("/api/machines/"):
            mid = path.rsplit("/", 1)[-1].upper()
            with PLANT.lock:
                m = PLANT.machines.get(mid)
                if m is None:
                    return self._json(404, {"error": f"Unknown machine: {mid}"})
                return self._json(200, m.public(with_history=True))
        if path == "/api/alerts":
            with PLANT.lock:
                return self._json(200, {"alerts": list(PLANT.alerts)})
        if path == "/api/report":
            return self._json(200, PLANT.report())
        if path.startswith("/api/"):
            return self._json(404, {"error": "Unknown API endpoint."})
        return self._serve_static(path)

    def do_POST(self):
        path = urlparse(self.path).path
        payload = self._read_json()
        if payload is None:
            return self._json(400, {"error": "Request body must be valid JSON."})

        if path == "/api/scenario":
            mid = str(payload.get("machine_id", "")).upper()
            fault = str(payload.get("fault", ""))
            if mid not in PLANT.machines:
                return self._json(400, {"error": f"Unknown machine_id: {mid or '(missing)'}"})
            if fault not in FAULTS:
                return self._json(400, {"error": f"fault must be one of: {', '.join(FAULTS)}"})
            m = PLANT.set_scenario(mid, fault)
            return self._json(200, {"ok": True, "machine_id": mid, "fault": fault,
                                    "message": f"Scenario '{fault}' started on {m.name} {mid}."})

        if path == "/api/maintenance":
            mid = str(payload.get("machine_id", "")).upper()
            if mid not in PLANT.machines:
                return self._json(400, {"error": f"Unknown machine_id: {mid or '(missing)'}"})
            m = PLANT.maintenance(mid)
            with PLANT.lock:
                return self._json(200, {"ok": True, "machine": m.public(),
                                        "message": f"Maintenance done on {m.name} {mid}. "
                                                   f"Readings restored to baseline."})

        if path == "/api/analyze":
            readings, error = validate_readings(payload)
            if error:
                return self._json(400, {"error": error})
            mid = str(payload.get("machine_id", "M-01")).upper()
            baseline = (PLANT.machines[mid].baseline if mid in PLANT.machines
                        else MACHINE_DEFS[0][3])
            result = analyze_readings(readings, baseline)
            result["readings"] = readings
            result["baseline_machine"] = mid if mid in PLANT.machines else "M-01"
            return self._json(200, result)

        if path.startswith("/api/alerts/") and path.endswith("/ack"):
            try:
                alert_id = int(path.split("/")[3])
            except (IndexError, ValueError):
                return self._json(400, {"error": "Invalid alert id."})
            with PLANT.lock:
                for a in PLANT.alerts:
                    if a["id"] == alert_id:
                        a["acknowledged"] = True
                        return self._json(200, {"ok": True, "alert": a})
            return self._json(404, {"error": f"Unknown alert id: {alert_id}"})

        return self._json(404, {"error": "Unknown API endpoint."})

    def _serve_static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        # Resolve inside STATIC_DIR only - no directory traversal.
        target = (STATIC_DIR / path.lstrip("/")).resolve()
        if STATIC_DIR.resolve() not in target.parents and target != STATIC_DIR.resolve():
            return self._json(403, {"error": "Forbidden."})
        if not target.is_file():
            return self._json(404, {"error": "Not found."})
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type",
                         CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)


def main():
    port = int(os.environ.get("PORT", "8000"))
    threading.Thread(target=simulator_loop, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("=" * 56)
    print("  SENTRA - Industrial Machine Failure Warning System")
    print(f"  Open:  http://localhost:{port}")
    print("  Stop:  Ctrl+C")
    print("=" * 56)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSENTRA stopped.")


if __name__ == "__main__":
    main()
