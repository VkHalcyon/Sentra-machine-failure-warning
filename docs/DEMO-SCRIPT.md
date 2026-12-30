# SENTRA — 3-Minute Judge Demo Script + Q&A

Simple English. Speak the base concept in your own words — don't memorise lines.
Numbers to keep exact: **6 machines, 8 sensors, 48 signals, every 2 seconds,
ISO 10816, vibration danger above 7.1 mm/s.**

---

## Before judges arrive (checklist)

- [ ] `python server.py` running, http://localhost:8000 open, loader finished
- [ ] Pump P-02 shows WATCH / Bearing Wear (it does this by itself on fresh start)
- [ ] If you already demoed once, restart the server for a clean story
- [ ] Browser zoom 100%, MOTION CAPTURE ON (top-right)

## The demo (3 minutes)

**0:00 — Hook (hero screen, move mouse slowly)**
> "Machines don't fail suddenly. They whisper first — vibration rises, bearing
> heats, noise changes. Problem is, nobody is watching 48 signals at 3 AM.
> SENTRA watches them continuously and warns before failure stops the line.
> This wireframe follows my mouse — motion capture. The shake you see is tied to
> the selected machine's real vibration value."

**0:35 — The engine (scroll to black section, one breath)**
> "Eight sensors per machine. We check ISO 10816 vibration zones, temperature
> limits, deviation from each machine's own baseline, z-scores and trend slope.
> No single sensor decides — correlated patterns diagnose the fault. Vibration
> plus heat plus noise means bearing wear. Every warning comes with evidence."

**1:00 — Live console (the proof)**
> "Six machines, live. Pump P-02 is already at WATCH — bearing wear starting.
> See the evidence: vibration 3.6 mm/s in ISO acceptable zone and rising,
> temperature up, acoustics up. Health 83 and falling. This is early warning —
> maintenance can plan, instead of production stopping."

**1:35 — Inject failure (select M-01 → Bearing Wear, keep talking while it degrades)**
> "Now I inject bearing wear into the induction motor. Watch: sensors degrade,
> health falls, severity climbs WATCH, WARNING… and an alert fires with the
> diagnosis, confidence and what to do. Trend chart shows vibration heading for
> the ISO danger line at 7.1. In a real plant this alert goes to maintenance
> hours or days before breakdown — that's the whole value: planned repair
> instead of unplanned downtime."

**2:20 — Recovery + analyzer**
> "Maintenance done — one reset, machine back to baseline health, alerts cleared."
> *(click Maintenance Reset)* "And the same engine works on manual readings —
> type any sensor values…" *(Analyzer → Critical preset)* "…instant verdict with
> evidence. In production, PLC or SCADA feeds these values automatically."

**2:50 — Close**
> "Sensors sense. Engine warns. Humans decide. SENTRA turns surprise breakdowns
> into scheduled maintenance. Thank you — happy to take questions."

## If something goes wrong live

- **Page blank / banner "Backend not reachable":** server stopped. Run
  `python server.py` again, refresh. Say: "One command, zero dependencies."
- **Fault degrading slowly:** that's realistic (~30 s to WARNING). Keep talking
  through evidence list; point at trend chart. Or use Analyzer Critical preset
  for an instant CRITICAL while it cooks.
- **Everything already CRITICAL from earlier demo:** restart server (Ctrl+C,
  `python server.py`) — fresh seeded story in 5 seconds.

## Likely judge Q&A (short honest answers)

**Q: Is this real sensor data?**
A: "This build uses a simulator so we can demo failure safely. The detection
engine is real — a PLC/SCADA feed POSTs the same 8 values to our API and
nothing else changes."

**Q: Why rules, not machine learning?**
A: "Rules are explainable — every alert shows its evidence, which maintenance
engineers trust. We use standard ISO 10816 thresholds. ML needs labelled
failure history; that's our next step once a plant gives us data. Rules first,
ML second — and rules keep working even with no training data."

**Q: How accurate is the remaining-life (RUL) estimate?**
A: "It's an extrapolation from health + degradation speed — a priority signal,
not a promise. It answers 'which machine do we service first', not the exact
failure hour. We label it as an estimate in the UI."

**Q: What if one sensor itself fails / gives wrong reading?**
A: "That's why no single sensor decides. Diagnosis needs correlated signals —
vibration AND heat AND noise. One lying sensor creates a WATCH, not a false
CRITICAL. Next step: sensor-health checks, e.g. frozen-value detection."

**Q: How is this different from a simple threshold alarm?**
A: "Threshold alarms fire late and cry wolf. SENTRA combines zones, baseline
deviation, trend slope and cross-sensor correlation, then names the fault and
the action. Earlier warning, fewer false alarms, and it tells you *what* is
failing, not just *that* something crossed a line."

**Q: Can it scale to a whole factory?**
A: "Architecture yes: stateless analysis API, machines are just data. Real
deployment adds a database for history, MQTT/OPC-UA ingestion from PLCs, and
alert routing to WhatsApp/email/CMMS. The engine logic stays the same."

**Q: What does it cost to deploy?**
A: "Software side: it runs on any small server — Python standard library, zero
licences. Real cost is sensors + installation per machine, which is exactly
why early warning pays back: one avoided unplanned stop covers many sensors."

**Q: Which fault is most common / most dangerous?**
A: "Bearing wear — it's the classic rotating-machine killer, which is why our
demo seeds it on the pump. It progresses through vibration, heat and noise
together, so correlation catches it early."

## One-line summary if you freeze

> "SENTRA reads 8 sensors on every machine every 2 seconds, spots abnormal
> patterns using ISO standards and cross-sensor correlation, and warns
> maintenance — with evidence — before the machine fails."
