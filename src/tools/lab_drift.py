from __future__ import annotations

from collections import defaultdict
from schemas.care_plan import LabDriftFlag, LabReading, Severity

# Canonical thresholds for deterministic drift rules
DRIFT_RULES: dict[str, dict] = {
    "serum_creatinine": {
        "pct_threshold": 25.0,
        "upper_limit": 1.4,
        "note": "Significant rise in serum creatinine; evaluate renal function and nephrotoxic/RAAS medications.",
        "related_meds": ["telmisartan", "losartan", "enalapril", "ramipril", "ibuprofen", "diclofenac", "metformin"],
    },
    "hemoglobin": {
        "pct_threshold": -15.0,
        "lower_limit": 10.0,
        "note": "Notable hemoglobin drop; screen for occult bleeding or nutritional/chronic anemia.",
        "related_meds": ["ecosprin", "aspirin", "clopidogrel", "warfarin", "apixaban"],
    },
    "potassium": {
        "pct_threshold": 15.0,
        "upper_limit": 5.2,
        "note": "Rising serum potassium; check potassium-sparing agents and ACEi/ARB therapy.",
        "related_meds": ["telmisartan", "spironolactone", "losartan", "ramipril"],
    },
}


def compute_lab_drift(
    labs: list[LabReading],
    active_salts: list[str] | None = None,
) -> list[LabDriftFlag]:
    """Deterministically detect longitudinal lab drift across dated readings."""
    active_lower = {s.lower() for s in (active_salts or [])}
    grouped: dict[str, list[LabReading]] = defaultdict(list)
    for reading in labs:
        grouped[reading.analyte.lower().strip()].append(reading)

    flags: list[LabDriftFlag] = []
    for analyte, readings in grouped.items():
        if len(readings) < 2:
            continue
        ordered = sorted(readings, key=lambda r: r.collected_at)
        baseline, latest = ordered[0], ordered[-1]
        if baseline.value == 0:
            continue

        pct_delta = round(((latest.value - baseline.value) / abs(baseline.value)) * 100.0, 1)
        rule = DRIFT_RULES.get(analyte)

        triggered = False
        severity = Severity.INFO
        note = f"{analyte} changed by {pct_delta:+.1f}% ({baseline.value} -> {latest.value} {latest.unit})."
        related_meds: list[str] = []

        if rule:
            pct_thresh = rule["pct_threshold"]
            if pct_thresh > 0 and pct_delta >= pct_thresh:
                triggered = True
            elif pct_thresh < 0 and pct_delta <= pct_thresh:
                triggered = True

            if "upper_limit" in rule and latest.value > rule["upper_limit"] and pct_delta > 0:
                triggered = True
            if "lower_limit" in rule and latest.value < rule["lower_limit"] and pct_delta < 0:
                triggered = True

            if triggered:
                severity = Severity.CRITICAL if abs(pct_delta) >= 40.0 else Severity.WARNING
                note = f"{rule['note']} ({baseline.value} -> {latest.value} {latest.unit}, {pct_delta:+.1f}%)."
                related_meds = [m for m in rule["related_meds"] if m in active_lower]
        elif abs(pct_delta) >= 30.0:
            triggered = True
            severity = Severity.WARNING

        if triggered:
            flags.append(
                LabDriftFlag(
                    analyte=analyte,
                    baseline_value=baseline.value,
                    latest_value=latest.value,
                    unit=latest.unit,
                    percent_delta=pct_delta,
                    severity=severity,
                    clinical_note=note,
                    related_medications=related_meds,
                )
            )

    return flags