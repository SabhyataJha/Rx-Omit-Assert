from __future__ import annotations

from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator


class GateDecision(str, Enum):
    PASS = "PASS"
    ABSTAIN = "ABSTAIN"


class Severity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class SpanRef(BaseModel):
    """Exact character-offset grounding into the raw source document."""
    doc_id: str = Field(..., description="Identifier of source note or lab report")
    start_char: int = Field(..., ge=0)
    end_char: int = Field(..., gt=0)
    quoted_text: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_offsets(self) -> "SpanRef":
        if self.end_char <= self.start_char:
            raise ValueError("end_char must be strictly greater than start_char")
        return self


class MedicationItem(BaseModel):
    generic_salt: str = Field(..., description="Normalized active ingredient/salt")
    brand_or_raw: str
    dose_value: float = Field(..., gt=0)
    dose_unit: str = Field(..., description="e.g., mg, mcg, mL, IU")
    frequency: str = Field(..., description="e.g., OD, BD, TDS, SOS")
    route: str = Field(default="oral")
    duration_days: Optional[int] = Field(default=None, ge=1)
    span: SpanRef


class RedFlagItem(BaseModel):
    symptom_or_trigger: str
    required_action: str
    urgency: Literal["IMMEDIATE_ER", "SAME_DAY_DOCTOR", "MONITOR"]
    span: SpanRef


class LabReading(BaseModel):
    analyte: str = Field(..., description="Canonical lab name, e.g., serum_creatinine")
    value: float
    unit: str
    collected_at: str = Field(..., description="ISO-8601 date or timestamp")
    span: SpanRef


class LabDriftFlag(BaseModel):
    """Output produced strictly by deterministic Python lab-drift tools."""
    analyte: str
    baseline_value: float
    latest_value: float
    unit: str
    percent_delta: float
    severity: Severity
    clinical_note: str
    related_medications: list[str] = Field(default_factory=list)


class ExtractedClinicalRecord(BaseModel):
    patient_id: str
    medications: list[MedicationItem]
    red_flags: list[RedFlagItem]
    labs: list[LabReading]
    follow_up_days: Optional[int] = Field(default=None, ge=1)


class CarePlanClaim(BaseModel):
    """Single patient-facing instruction in plain English / Hinglish."""
    claim_id: str
    category: Literal["MEDICATION", "RED_FLAG", "LAB_ACTION", "FOLLOW_UP", "LIFESTYLE"]
    hinglish_text: str = Field(..., min_length=5)
    english_gloss: str = Field(..., min_length=5)
    supporting_spans: list[SpanRef] = Field(..., min_length=1)


class AuditViolation(BaseModel):
    rule_code: Literal[
        "DROPPED_RED_FLAG",
        "DOSE_MISMATCH",
        "UNGROUNDED_CLAIM",
        "UNADDRESSED_LAB_DRIFT",
        "MISSING_LAB_TIMESTAMP",
    ]
    detail: str
    severity: Severity


class VerifierGateResult(BaseModel):
    decision: GateDecision
    violations: list[AuditViolation] = Field(default_factory=list)
    abstention_reason: Optional[str] = None

    @model_validator(mode="after")
    def enforce_abstention_invariant(self) -> "VerifierGateResult":
        has_critical = any(v.severity == Severity.CRITICAL for v in self.violations)
        if has_critical and self.decision != GateDecision.ABSTAIN:
            raise ValueError("CRITICAL violations must force GateDecision.ABSTAIN")
        if self.decision == GateDecision.ABSTAIN and not self.abstention_reason:
            raise ValueError("ABSTAIN decision requires a non-empty abstention_reason")
        return self


class CompiledCarePlanBundle(BaseModel):
    patient_id: str
    extracted: ExtractedClinicalRecord
    lab_drift_flags: list[LabDriftFlag]
    patient_claims: list[CarePlanClaim]
    gate: VerifierGateResult