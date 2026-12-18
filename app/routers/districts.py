from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.security import require_admin
from app.models import District
from app.schemas import DistrictIn, DistrictOut

router = APIRouter(prefix="/districts", tags=["districts"])


def _get(db: Session, district_id: int) -> District:
    d = db.get(District, district_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "District not found")
    return d


@router.post("", response_model=DistrictOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def create_district(body: DistrictIn, db: Session = Depends(get_db)):
    if db.scalar(select(District.id).where(District.name == body.name)):
        raise HTTPException(status.HTTP_409_CONFLICT, "District name already exists")
    d = District(**body.model_dump())
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


@router.get("", response_model=list[DistrictOut])
def list_districts(db: Session = Depends(get_db)):
    return db.scalars(select(District).order_by(District.id)).all()


@router.get("/{district_id}", response_model=DistrictOut)
def get_district(district_id: int, db: Session = Depends(get_db)):
    return _get(db, district_id)


@router.put("/{district_id}", response_model=DistrictOut, dependencies=[Depends(require_admin)])
def update_district(district_id: int, body: DistrictIn, db: Session = Depends(get_db)):
    d = _get(db, district_id)
    for k, v in body.model_dump().items():
        setattr(d, k, v)
    db.commit()
    db.refresh(d)
    return d


@router.delete("/{district_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
def delete_district(district_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, district_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
