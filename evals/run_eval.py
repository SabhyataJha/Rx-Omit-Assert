from __future__ import annotations

import json
import re
from pathlib import Path

from schemas.care_plan import CarePlanClaim, LabReading, RedFlagItem, SpanRef
from src.pipeline.verifier import verify_care_plan
from src.tools.lab_drift import compute_lab_drift


def _heuristic_red_flags(discharge_text: str, doc_id: str) -> list[RedFlagItem]:
    """Lightweight baseline extractor for offline deterministic eval cases."""
    match = re.search(r"Red flag:\s*(.+)$", discharge_text, re.IGNORECASE)
    if not match:
        return []
    quoted = match.group(0)
    return [
        RedFlagItem(
            symptom_or_trigger=match.group(1).strip(),
            required_action="Seek medical evaluation immediately",
            urgency="IMMEDIATE_ER",
            span=SpanRef(
                doc_id=doc_id,
                start_char=match.start(),
                end_char=match.end(),
                quoted_text=quoted,
            ),
        )
    ]


def main() -> None:
    dataset_path = Path("evals/planted_errors.jsonl")
    cases = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    passed = 0
    for case in cases:
        case_id = case["case_id"]
        discharge = case["discharge_text"]
        labs = [
            LabReading(
                analyte=item["analyte"],
                value=item["value"],
                unit=item["unit"],
                collected_at=item["collected_at"],
                span=SpanRef(doc_id=case_id, start_char=0, end_char=1, quoted_text="L"),
            )
            for item in case.get("labs", [])
        ]
        claims = [CarePlanClaim(**c) for c in case["candidate_claims"]]
        red_flags = _heuristic_red_flags(discharge, case_id)
        drift_flags = compute_lab_drift(labs)
        result = verify_care_plan(discharge, red_flags, labs, drift_flags, claims)

        ok = result.decision.value == case["expected_gate"]
        passed += int(ok)
        status = "OK" if ok else "FAIL"
        print(f"[{status}] {case_id}: expected={case['expected_gate']} got={result.decision.value}")
        if result.abstention_reason:
            print(f"       reason: {result.abstention_reason}")

    print(f"\nBenchmark Score: {passed}/{len(cases)} ({(passed / len(cases)) * 100:.1f}%)")


if __name__ == "__main__":
    main()