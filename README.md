# Rx-Omit-Assert

Omission-audited care-plan compiler and longitudinal lab-drift verifier for SabhyataJha/Rx-Omit-Assert. Pairs Gemini structured extraction with deterministic checks, span-grounded Hinglish care plans, a PASS / ABSTAIN verifier gate, and a FastAPI backend serving web/index.html.

## Architecture

1. Structured Extraction (src/pipeline/compiler.py, schemas/care_plan.py): Extracts medications, red flags, labs, and character-offset SpanRef quotes into Pydantic v2 models.
2. Deterministic Lab-Drift Audit (src/tools/lab_drift.py): Flags longitudinal lab shifts and links them to active medications.
3. Verifier Gate & Repair Loop (src/pipeline/verifier.py): Enforces PASS / ABSTAIN rules (DOSE_MISMATCH, DROPPED_RED_FLAG, UNADDRESSED_LAB_DRIFT) with retry/repair support.
4. API & UI (src/api.py, web/index.html): Exposes GET /health, POST /api/compile, and static UI hosting.

## Quickstart & Benchmark Results

- Planted-Error Benchmark: 4/4 (100.0%) across DROPPED_RED_FLAG, DOSE_MISMATCH, UNADDRESSED_LAB_DRIFT, and clean PASS cases (evals/planted_errors.jsonl, evals/run_eval.py).

- Commands: ruff check ., pytest -q, python evals/run_eval.py, uvicorn src.api:app --reload
- Local Endpoints: http://127.0.0.1:8000 (UI), http://127.0.0.1:8000/health, http://127.0.0.1:8000/docs
