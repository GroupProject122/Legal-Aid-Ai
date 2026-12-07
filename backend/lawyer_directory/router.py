"""FastAPI routes for the Delhi-only public lawyer directory and admin management."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

import auth
from lawyer_directory import db

router = APIRouter(tags=["lawyer-directory"])
DELHI_STATE = "Delhi"


def require_admin(request: Request) -> dict:
    user = auth.user_for_session(request.cookies.get(auth.SESSION_COOKIE))
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in.")
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return user


def is_delhi(value: str | None) -> bool:
    return (value or "").strip().casefold() in {"delhi", "nct of delhi", "national capital territory of delhi"}


class LawyerCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    enrollment_number: str | None = None
    enrollment_year: int | None = Field(default=None, ge=1900, le=2100)
    state_bar_council: str | None = None
    state: str | None = None
    district: str | None = None
    city: str | None = None
    office_address: str | None = None
    professional_phone: str | None = None
    professional_email: str | None = None
    phone_public: bool = False
    email_public: bool = False
    specializations: list[str] = Field(default_factory=list)


class StatusUpdate(BaseModel):
    credential_status: str


@router.get("/api/lawyers")
def list_lawyers(
    district: str | None = Query(default=None, max_length=100),
    city: str | None = Query(default=None, max_length=100),
    specialization: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """Return Delhi profiles only. State is fixed server-side."""
    try:
        return db.search_lawyers(
            state=DELHI_STATE,
            district=district,
            city=city,
            specialization=specialization,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/lawyers/{lawyer_id}")
def lawyer_detail(lawyer_id: int) -> dict:
    lawyer = db.get_lawyer(lawyer_id)
    if lawyer is None or not is_delhi(lawyer.get("state")):
        raise HTTPException(status_code=404, detail="Delhi lawyer profile not found.")
    return lawyer


@router.post("/api/admin/lawyers", status_code=201)
def create_lawyer(payload: LawyerCreate, request: Request) -> dict:
    require_admin(request)
    if not is_delhi(payload.state):
        raise HTTPException(status_code=400, detail="Only Delhi lawyer profiles can be added.")
    try:
        data = payload.model_dump() if hasattr(payload, "model_dump") else payload.dict()
        data["state"] = DELHI_STATE
        lawyer_id = db.add_lawyer(data)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": lawyer_id, "status": "created"}


@router.patch("/api/admin/lawyers/{lawyer_id}/credential-status")
def update_lawyer_status(lawyer_id: int, payload: StatusUpdate, request: Request) -> dict:
    require_admin(request)
    try:
        updated = db.set_credential_status(lawyer_id, payload.credential_status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Lawyer profile not found.")
    return {"id": lawyer_id, "credential_status": payload.credential_status}


@router.post("/api/admin/lawyers/import-csv")
async def import_lawyers_csv(
    request: Request,
    file: UploadFile = File(...),
    source_name: str = Query(default="Admin CSV upload", max_length=200),
    source_url: str | None = Query(default=None, max_length=1000),
) -> dict:
    require_admin(request)
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Upload a .csv file.")
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV file must be 5 MB or smaller.")
    try:
        text = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or "full_name" not in reader.fieldnames:
            raise ValueError("CSV must include a full_name column.")
        created, skipped = 0, 0
        for row in reader:
            try:
                if not is_delhi(row.get("state")):
                    skipped += 1
                    continue
                specs = [
                    value.strip()
                    for value in (row.get("specializations") or "").split("|")
                    if value.strip()
                ]
                lawyer_id = db.add_lawyer({
                    "full_name": row.get("full_name"),
                    "enrollment_number": row.get("enrollment_number"),
                    "enrollment_year": int(row["enrollment_year"])
                    if (row.get("enrollment_year") or "").isdigit() else None,
                    "state_bar_council": row.get("state_bar_council"),
                    "state": DELHI_STATE,
                    "district": row.get("district"),
                    "city": row.get("city"),
                    "office_address": row.get("office_address"),
                    "professional_phone": row.get("professional_phone"),
                    "professional_email": row.get("professional_email"),
                    "phone_public": (row.get("phone_public") or "").lower() in {"1", "true", "yes"},
                    "email_public": (row.get("email_public") or "").lower() in {"1", "true", "yes"},
                    "specializations": specs,
                    "credential_status": "imported_unverified",
                })
                db.add_source(lawyer_id, source_name, source_url, "csv")
                created += 1
            except (ValueError, TypeError):
                skipped += 1
        return {"records_created": created, "records_skipped": skipped}
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
