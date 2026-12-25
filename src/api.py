from __future__ import annotations

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from schemas.care_plan import CompiledCarePlanBundle, LabReading
from src.pipeline.compiler import compile_care_plan

load_dotenv()

app = FastAPI(
    title="Rx-Omit-Assert",
    description="Omission-Audited Care-Plan Compiler & Longitudinal Lab-Drift Verifier",
    version="0.1.0",
)


class CompileRequest(BaseModel):
    patient_id: str = Field(default="PT-DEMO-01", min_length=1)
    doc_id: str = Field(default="NOTE-01", min_length=1)
    discharge_text: str = Field(..., min_length=10)
    external_labs: list[LabReading] = Field(default_factory=list)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/compile", response_model=CompiledCarePlanBundle)
def compile_endpoint(req: CompileRequest) -> CompiledCarePlanBundle:
    try:
        return compile_care_plan(
            patient_id=req.patient_id,
            doc_id=req.doc_id,
            discharge_text=req.discharge_text,
            external_labs=req.external_labs,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


app.mount("/", StaticFiles(directory="web", html=True), name="web")
