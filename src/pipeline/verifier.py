from __future__ import annotations

import re

from schemas.care_plan import (
    AuditViolation,
    CarePlanClaim,
    GateDecision,
    LabDriftFlag,
    LabReading,
    RedFlagItem,
    Severity,
    VerifierGateResult,
)

DOSE_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|ml|g|iu)\b", re.IGNORECASE)


def _extract_doses(text: str) -> set[tuple[float, str]]:
    return {(float(m.group(1)), m.group(2).lower()) for m in DOSE_PATTERN.finditer(text)}


def verify_care_plan(
    raw_discharge: str,
    red_flags: list[RedFlagItem],
    labs: list[LabReading],
    drift_flags: list[LabDriftFlag],
    claims: list[CarePlanClaim],
) -> VerifierGateResult:
    """Deterministic safety & omission assertion gate."""
    violations: list[AuditViolation] = []

    # 1. Every claim must map to an exact substring in raw_discharge
    for claim in claims:
        for span in claim.supporting_spans:
            if span.quoted_text not in raw_discharge:
                violations.append(
                    AuditViolation(
                        rule_code="UNGROUNDED_CLAIM",
                        detail=f"Claim {claim.claim_id} cites non-matching quote: '{span.quoted_text}'",
                        severity=Severity.CRITICAL,
                    )
                )

    # 2. Check numeric dosage consistency between supporting span and generated claim
    for claim in claims:
        if claim.category != "MEDICATION":
            continue
        source_doses: set[tuple[float, str]] = set()
        for span in claim.supporting_spans:
            source_doses |= _extract_doses(span.quoted_text)
        claim_doses = _extract_doses(claim.english_gloss) | _extract_doses(claim.hinglish_text)
        if source_doses and claim_doses and not claim_doses.issubset(source_doses):
            violations.append(
                AuditViolation(
                    rule_code="DOSE_MISMATCH",
                    detail=f"Claim {claim.claim_id} doses {claim_doses} do not match source {source_doses}",
                    severity=Severity.CRITICAL,
                )
            )

    # 3. Every extracted red flag must have a corresponding RED_FLAG claim
    red_flag_claims = [c for c in claims if c.category == "RED_FLAG"]
    if red_flags and not red_flag_claims:
        violations.append(
            AuditViolation(
                rule_code="DROPPED_RED_FLAG",
                detail=f"{len(red_flags)} discharge red flag(s) omitted from patient care plan.",
                severity=Severity.CRITICAL,
            )
        )

    # 4. Longitudinal lab readings must carry non-empty timestamps
    if any(not lab.collected_at.strip() for lab in labs):
        violations.append(
            AuditViolation(
                rule_code="MISSING_LAB_TIMESTAMP",
                detail="One or more lab readings lack a collection timestamp.",
                severity=Severity.CRITICAL,
            )
        )

    # 5. Any detected lab drift must be addressed by a LAB_ACTION or FOLLOW_UP claim
    if drift_flags:
        lab_claims = [c for c in claims if c.category in {"LAB_ACTION", "FOLLOW_UP"}]
        if not lab_claims:
            analytes = ", ".join(d.analyte for d in drift_flags)
            violations.append(
                AuditViolation(
                    rule_code="UNADDRESSED_LAB_DRIFT",
                    detail=f"Significant longitudinal drift detected ({analytes}) with no patient action claim.",
                    severity=Severity.CRITICAL,
                )
            )

    has_critical = any(v.severity == Severity.CRITICAL for v in violations)
    if has_critical:
        reasons = "; ".join(f"[{v.rule_code}] {v.detail}" for v in violations)
        return VerifierGateResult(
            decision=GateDecision.ABSTAIN,
            violations=violations,
            abstention_reason=reasons,
        )

    return VerifierGateResult(decision=GateDecision.PASS, violations=violations)