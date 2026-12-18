from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.security import require_admin
from app.models import District, Reading
from app.schemas import ReadingIn, ReadingOut, ReadingUpdate, to_naive_utc

router = APIRouter(prefix="/readings", tags=["readings"])


def _get(db: Session, reading_id: int) -> Reading:
    r = db.get(Reading, reading_id)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reading not found")
    return r


@router.post("", response_model=ReadingOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def create_reading(body: ReadingIn, db: Session = Depends(get_db)):
    if db.get(District, body.district_id) is None:
        raise HTTPException(422, "Unknown district_id")
    if db.scalar(select(Reading.id).where(Reading.district_id == body.district_id, Reading.observed_at == body.observed_at)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Reading for this district and hour already exists")
    r = Reading(**body.model_dump())
    db.add(r)
    db.commit()
    db.refresh(r)
    return r


@router.get("", response_model=list[ReadingOut])
def list_readings(
    district_id: int | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = 500,
    db: Session = Depends(get_db),
):
    stmt = select(Reading).order_by(Reading.observed_at.desc()).limit(min(limit, 5000))
    if district_id is not None:
        stmt = stmt.where(Reading.district_id == district_id)
    if start is not None:
        stmt = stmt.where(Reading.observed_at >= to_naive_utc(start))
    if end is not None:
        stmt = stmt.where(Reading.observed_at <= to_naive_utc(end))
    return db.scalars(stmt).all()


@router.get("/{reading_id}", response_model=ReadingOut)
def get_reading(reading_id: int, db: Session = Depends(get_db)):
    return _get(db, reading_id)


@router.put("/{reading_id}", response_model=ReadingOut, dependencies=[Depends(require_admin)])
def update_reading(reading_id: int, body: ReadingUpdate, db: Session = Depends(get_db)):
    r = _get(db, reading_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:  # pm25 and source are NOT NULL
            setattr(r, field, value)
    db.commit()
    db.refresh(r)
    return r


@router.delete("/{reading_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
def delete_reading(reading_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, reading_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
