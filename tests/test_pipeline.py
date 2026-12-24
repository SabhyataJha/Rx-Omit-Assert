from __future__ import annotations

import json
from pathlib import Path

from schemas.care_plan import CarePlanClaim, LabReading, RedFlagItem, SpanRef
from src.pipeline.verifier import verify_care_plan
from src.tools.lab_drift import compute_lab_drift


def test_creatinine_drift_detected() -> None:
    labs = [
        LabReading(
            analyte="serum_creatinine",
            value=1.1,
            unit="mg/dL",
            collected_at="2026-10-01",
            span=SpanRef(doc_id="l1", start_char=0, end_char=1, quoted_text="1"),
        ),
        LabReading(
            analyte="serum_creatinine",
            value=1.9,
            unit="mg/dL",
            collected_at="2026-12-20",
            span=SpanRef(doc_id="l2", start_char=0, end_char=1, quoted_text="1"),
        ),
    ]
    flags = compute_lab_drift(labs, active_salts=["telmisartan"])
    assert len(flags) == 1
    assert flags[0].analyte == "serum_creatinine"
    assert "telmisartan" in flags[0].related_medications


def test_dose_flip_abstains() -> None:
    raw = "Tab Ecosprin 75 mg OD after breakfast."
    claims = [
        CarePlanClaim(
            claim_id="c1",
            category="MEDICATION",
            hinglish_text="Nashte ke baad Ecosprin 750 mg roz lein.",
            english_gloss="Take Ecosprin 750 mg once daily after breakfast.",
            supporting_spans=[
                SpanRef(doc_id="n1", start_char=0, end_char=len(raw), quoted_text=raw)
            ],
        )
    ]
    res = verify_care_plan(raw, red_flags=[], labs=[], drift_flags=[], claims=claims)
    assert res.decision.value == "ABSTAIN"
    assert any(v.rule_code == "DOSE_MISMATCH" for v in res.violations)


def test_clean_plan_passes() -> None:
    raw = "Tab Pantoprazole 40 mg OD. Red flag: Visit clinic if chest tightness occurs."
    red_flags = [
        RedFlagItem(
            symptom_or_trigger="chest tightness",
            required_action="Visit clinic",
            urgency="SAME_DAY_DOCTOR",
            span=SpanRef(
                doc_id="n1",
                start_char=25,
                end_char=len(raw),
                quoted_text="Red flag: Visit clinic if chest tightness occurs.",
            ),
        )
    ]
    claims = [
        CarePlanClaim(
            claim_id="c1",
            category="MEDICATION",
            hinglish_text="Pantoprazole 40 mg roz lein.",
            english_gloss="Take Pantoprazole 40 mg daily.",
            supporting_spans=[
                SpanRef(doc_id="n1", start_char=0, end_char=23, quoted_text="Tab Pantoprazole 40 mg OD.")
            ],
        ),
        CarePlanClaim(
            claim_id="c2",
            category="RED_FLAG",
            hinglish_text="Seene mein jakdan ho toh clinic jayein.",
            english_gloss="Visit clinic if chest tightness occurs.",
            supporting_spans=[
                SpanRef(
                    doc_id="n1",
                    start_char=25,
                    end_char=len(raw),
                    quoted_text="Red flag: Visit clinic if chest tightness occurs.",
                )
            ],
        ),
    ]
    res = verify_care_plan(raw, red_flags=red_flags, labs=[], drift_flags=[], claims=claims)
    assert res.decision.value == "PASS"


def test_planted_errors_jsonl_valid() -> None:
    lines = Path("evals/planted_errors.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    assert len(rows) >= 4