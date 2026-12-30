# SENTRA — Industrial Machine Failure Warning System

**Problem statement:** *Continuously analyzes multiple machine sensor readings and
identifies abnormal patterns that may indicate an upcoming failure.*

SENTRA watches **6 machines × 8 sensors = 48 live signals**, fuses them with
ISO 10816 vibration zones + multi-sensor correlation rules, and warns **before**
failure — with a health score, failure risk, named diagnosis, human-readable
evidence, recommended action, and estimated remaining life (RUL hours).

> Sensors sense. Engine warns. Humans decide.

---

## Run it (30 seconds, no installs)

You only need Python 3. No `pip install`, no `npm install`, no internet.

**Windows (easiest):** double-click **`START-SENTRA.bat`** — it starts the server
and opens your browser.

**Or manually, any OS:**

```powershell
cd industrial-failure-warning
python server.py
```

Then open **http://localhost:8000** in your browser. Stop with `Ctrl+C`.

Port already busy? PowerShell: `$env:PORT=8010; python server.py` → http://localhost:8010

---

## 2-minute demo for judges

1. **Open the page.** Loader → hero with rotating wireframe motor. Move your mouse:
   the machine follows (motion capture), dotted coordinate trail + `x: / y:` labels.
   Toggle **MOTION CAPTURE** top-right to prove it's live.
2. **Scroll to Live Console.** Pump **P-02** already shows **WATCH / Bearing Wear**
   (seeded early degradation — vibration 3.6 mm/s, temp rising). Read the evidence list.
3. **Inject a fault:** select **Induction Motor M-01** → click **Bearing Wear**.
   Watch health fall, severity climb WATCH → WARNING → CRITICAL over ~30 seconds,
   an **alert** appears in the feed, trend chart rises toward the ISO danger line.
4. **Acknowledge** the alert, then click **✓ Maintenance Reset** — readings restore,
   health returns to ~97, alerts clear.
5. **Manual Analyzer:** click **Critical** preset → instant verdict with evidence.
   Change one number (e.g. vibration to 1.5) and re-analyze to show it's a real engine.
6. Try other faults: **Overload** (current + load + temp), **Pressure Anomaly** on
   Pump P-02 (cavitation), **Lubrication Failure** (oil quality collapses).

Full script + judge Q&A: [`docs/DEMO-SCRIPT.md`](docs/DEMO-SCRIPT.md)

---

## How it works

```
Simulator (2s tick) ──► Detection engine ──► API (JSON) ──► Frontend (polls 2s)
6 machines, random      ISO zones, thresholds,   /api/machines    wireframe hero,
walk + fault            z-scores, EWMA trend,    /api/alerts      live console,
degradation             correlation diagnosis    /api/analyze     analyzer
```

**Machines:** Induction Motor M-01 · Centrifugal Pump P-02 · Air Compressor C-03 ·
CNC Spindle S-04 · Conveyor Drive V-05 · Gearbox G-06

**Sensors per machine:** vibration (mm/s), bearing temperature (°C), motor current (A),
pressure (bar), rpm, acoustic noise (dB), oil quality (%), load (%).

### Detection rules (the honest engineering)

| Signal | Rule |
|---|---|
| Vibration | ISO 10816-3 Class II: <2.3 good · 2.3–4.5 acceptable · 4.5–7.1 alert · >7.1 danger (mm/s) |
| Bearing temp | alert ≥80 °C, danger ≥90 °C |
| Motor current | deviation vs machine baseline (+15% warn, +35% danger) |
| Pressure | deviation vs baseline (±15% warn, ±35% danger) |
| Acoustic | warn ≥80 dB, danger ≥90 dB |
| Oil quality | warn ≤60%, danger ≤35% |
| Load | warn ≥90%, danger ≥105% |
| Trend | EWMA + rate-of-change over history; rising trends add evidence |

**Correlation diagnosis** (no single sensor decides):

| Diagnosis | Pattern |
|---|---|
| Bearing wear | vibration ↑ + temperature ↑ + acoustic ↑ |
| Misalignment | vibration ↑ + current ↑, temperature only mild |
| Overheating | temperature high + current ↑ |
| Overload | current ↑ + load ↑ + temperature ↑ |
| Lubrication failure | oil quality ↓↓ + temperature ↑ + vibration ↑ |
| Pressure anomaly / cavitation | pressure off-baseline + vibration ↑ + acoustic ↑ |

Health score blends average sensor condition with the single worst sensor, so one
dangerous reading can't hide behind seven healthy ones. Severity:
**NORMAL → WATCH → WARNING → CRITICAL**. Alerts fire on escalation to
WARNING/CRITICAL (deduplicated per machine + diagnosis) and can be acknowledged.

### API

| Endpoint | What |
|---|---|
| `GET /api/health` | service status |
| `GET /api/machines` | all machines: live readings + full analysis |
| `GET /api/machines/<id>` | one machine + last 60 history points |
| `POST /api/scenario` | `{"machine_id":"M-01","fault":"bearing_wear"}` — faults: normal, bearing_wear, misalignment, overheating, overload, lubrication, pressure_anomaly |
| `POST /api/maintenance` | `{"machine_id":"M-01"}` — reset to baseline, clear its alerts |
| `POST /api/analyze` | 8 sensor values → health, severity, diagnosis, evidence, RUL |
| `GET /api/alerts` | alert feed |
| `POST /api/alerts/<id>/ack` | acknowledge an alert |
| `GET /api/report` | plant summary: counts by severity, avg health, worst machine |

Example:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/analyze -ContentType "application/json" -Body '{"vibration_mm_s":6.2,"bearing_temp_c":86,"motor_current_a":49,"pressure_bar":2.0,"rpm":1460,"acoustic_db":85,"oil_quality_pct":64,"load_pct":72}'
```

### Tests

```powershell
python -m unittest discover tests -v
```

14 tests: healthy → NORMAL, each fault pattern → correct diagnosis, ISO zones,
evidence contains real numbers, RUL healthy > degraded, input validation.

---

## Honest limits (say this before judges ask)

- Sensor data comes from a **built-in simulator** (random walk + fault degradation),
  not a real PLC. In a real plant, PLC/SCADA/IoT feeds would POST the same 8 values
  to `/api/analyze` — the engine doesn't change.
- Thresholds are standard starting points (ISO 10816 etc.); a real deployment tunes
  baselines per machine with maintenance engineers and historical failure data.
- RUL is an extrapolation estimate, not a guarantee — it prioritizes maintenance,
  it doesn't promise an exact failure hour.
- Diagnosis is rule-based correlation (explainable, no black box). ML on labelled
  failure history would be the next step.

## File map

```
industrial-failure-warning/
├── server.py            backend: simulator + detection engine + API + static server
├── START-SENTRA.bat     Windows double-click launcher
├── static/
│   ├── index.html       page structure (hero, engine, showcase, console, analyzer)
│   ├── styles.css       design system (grey / black / signal red / orange)
│   └── app.js           wireframe canvases, motion capture, live polling, charts
├── tests/test_engine.py 14 unit tests for the detection engine
└── docs/DEMO-SCRIPT.md  3-minute judge demo + Q&A
```

Design note: the visual language (light grey, near-black panels, signal red,
segmented gear-ring, dotted coordinate trails, huge grotesque headlines) is adapted
from the reference site the team supplied; all content, logo and machine wireframes
are original to SENTRA.
