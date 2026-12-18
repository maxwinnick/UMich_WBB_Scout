"""Calibration extras: Team-Neutral Talent fit, validation, and the staff survey."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.util import clean

router = APIRouter(prefix="/api/calibration", tags=["calibration"])


@router.get("/talent")
def talent():
    """Fitted TNT parameters + the last validation run."""
    from app.analytics import views
    from app.model_validation import last

    return clean({"params": views().talent, "validation": last()})


@router.post("/validate")
def validate():
    from app.model_validation import run

    return clean(run(save=True))


class BuildIn(BaseModel):
    n: int = 50
    cross: int = 10
    seed: int = 7
    note: str = ""


@router.get("/survey")
def survey_get(survey_id: str | None = None):
    from app import survey

    return clean({"runs": survey.runs(), "agreement": survey.agreement(survey_id)})


@router.post("/survey/build")
def survey_build(body: BuildIn):
    from app import survey

    try:
        out = survey.build_sample(n=body.n, cross=body.cross, seed=body.seed, note=body.note)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return clean({"survey_id": out["survey_id"], "n_items": len(out["items"])})


@router.get("/survey/{survey_id}/export")
def survey_export(survey_id: str, rater: str):
    from app import survey

    if survey.items(survey_id).empty:
        raise HTTPException(404, "unknown survey")
    text = survey.export_csv(survey_id, rater.strip() or "rater")
    fname = f"{survey_id}_{survey._slug(rater)}.csv"
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{fname}"'})


class ImportIn(BaseModel):
    files: dict[str, str]  # filename -> CSV text (read in the browser)


@router.post("/survey/import")
def survey_import(body: ImportIn):
    from app import survey

    return clean(survey.import_texts(body.files))


@router.post("/survey/fit")
def survey_fit(survey_id: str | None = None):
    from app import survey

    return clean(survey.fit(survey_id))
