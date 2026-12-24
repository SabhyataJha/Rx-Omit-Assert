from __future__ import annotations

import os

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from schemas.care_plan import (
    CarePlanClaim,
    CompiledCarePlanBundle,
    ExtractedClinicalRecord,
    GateDecision,
    LabDriftFlag,
    LabReading,
)
from src.pipeline.verifier import verify_care_plan
from src.tools.lab_drift import compute_lab_drift

DEFAULT_MODEL = "gemini-3-flash-preview"


class _DraftClaimsPayload(BaseModel):
    claims: list[CarePlanClaim] = Field(..., min_length=1)


def _get_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("Set GEMINI_API_KEY in your environment or .env file.")
    return genai.Client(api_key=api_key)


def extract_clinical_record(
    client: genai.Client,
    patient_id: str,
    doc_id: str,
    discharge_text: str,
    model: str = DEFAULT_MODEL,
) -> ExtractedClinicalRecord:
    prompt = f"""Extract all medications, red flags, labs, and follow-up timing from this clinical note.
Rules:
- Every span MUST set doc_id="{doc_id}" and copy an EXACT verbatim substring from the note into quoted_text.
- Set start_char and end_char to the exact 0-based character offsets of quoted_text in the note.
- Do not invent doses, frequencies, or red flags not explicitly stated.

Patient ID: {patient_id}
Clinical Note:
{discharge_text}
"""
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=ExtractedClinicalRecord,
        ),
    )
    record = ExtractedClinicalRecord.model_validate_json(resp.text)
    record.patient_id = patient_id
    return record


def _draft_claims(
    client: genai.Client,
    doc_id: str,
    discharge_text: str,
    extracted: ExtractedClinicalRecord,
    drift_flags: list[LabDriftFlag],
    prior_violations: str | None = None,
    model: str = DEFAULT_MODEL,
) -> list[CarePlanClaim]:
    repair_block = (
        f"\nPREVIOUS ATTEMPT FAILED VERIFICATION:\n{prior_violations}\nFix every listed violation strictly.\n"
        if prior_violations
        else ""
    )
    prompt = f"""Compile a patient-safe care plan in natural Hinglish + clear English gloss.
Hard Constraints:
1. Every claim MUST include at least one supporting_span with doc_id="{doc_id}" and an EXACT verbatim substring from the Clinical Note.
2. Every extracted medication's numeric dose and unit MUST match the source span verbatim.
3. Every extracted red flag MUST have a dedicated category="RED_FLAG" claim.
4. If lab_drift_flags is non-empty, include at least one category="LAB_ACTION" or "FOLLOW_UP" claim explaining the lab trend and clinician review.
{repair_block}
Clinical Note:
{discharge_text}

Extracted Record JSON:
{extracted.model_dump_json()}

Deterministic Lab-Drift Flags JSON:
{[f.model_dump() for f in drift_flags]}
"""
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=_DraftClaimsPayload,
        ),
    )
    return _DraftClaimsPayload.model_validate_json(resp.text).claims


def compile_care_plan(
    patient_id: str,
    doc_id: str,
    discharge_text: str,
    external_labs: list[LabReading] | None = None,
    model: str = DEFAULT_MODEL,
    max_retries: int = 1,
) -> CompiledCarePlanBundle:
    """End-to-end extraction, deterministic lab-drift audit, compilation, and abstention gate."""
    client = _get_client()
    extracted = extract_clinical_record(client, patient_id, doc_id, discharge_text, model=model)

    all_labs = list(extracted.labs) + list(external_labs or [])
    active_salts = [m.generic_salt for m in extracted.medications]
    drift_flags = compute_lab_drift(all_labs, active_salts=active_salts)

    violations_feedback: str | None = None
    claims: list[CarePlanClaim] = []
    gate = None

    for _attempt in range(max_retries + 1):
        claims = _draft_claims(
            client=client,
            doc_id=doc_id,
            discharge_text=discharge_text,
            extracted=extracted,
            drift_flags=drift_flags,
            prior_violations=violations_feedback,
            model=model,
        )
        gate = verify_care_plan(
            raw_discharge=discharge_text,
            red_flags=extracted.red_flags,
            labs=all_labs,
            drift_flags=drift_flags,
            claims=claims,
        )
        if gate.decision == GateDecision.PASS:
            break
        violations_feedback = gate.abstention_reason

    assert gate is not None
    return CompiledCarePlanBundle(
        patient_id=patient_id,
        extracted=extracted,
        lab_drift_flags=drift_flags,
        patient_claims=claims,
        gate=gate,
    )