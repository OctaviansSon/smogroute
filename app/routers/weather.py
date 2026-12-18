from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.security import require_admin
from app.models import District, WeatherObs
from app.schemas import WeatherIn, WeatherOut, WeatherUpdate

router = APIRouter(prefix="/weather", tags=["weather"])


def _get(db: Session, weather_id: int) -> WeatherObs:
    w = db.get(WeatherObs, weather_id)
    if w is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Weather observation not found")
    return w


@router.post("", response_model=WeatherOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
def create_weather(body: WeatherIn, db: Session = Depends(get_db)):
    if db.get(District, body.district_id) is None:
        raise HTTPException(422, "Unknown district_id")
    if db.scalar(select(WeatherObs.id).where(WeatherObs.district_id == body.district_id, WeatherObs.observed_at == body.observed_at)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Weather for this district and hour already exists")
    w = WeatherObs(**body.model_dump())
    db.add(w)
    db.commit()
    db.refresh(w)
    return w


@router.get("", response_model=list[WeatherOut])
def list_weather(district_id: int | None = None, db: Session = Depends(get_db)):
    stmt = select(WeatherObs).order_by(WeatherObs.observed_at.desc()).limit(1000)
    if district_id is not None:
        stmt = stmt.where(WeatherObs.district_id == district_id)
    return db.scalars(stmt).all()


@router.get("/{weather_id}", response_model=WeatherOut)
def get_weather(weather_id: int, db: Session = Depends(get_db)):
    return _get(db, weather_id)


@router.put("/{weather_id}", response_model=WeatherOut, dependencies=[Depends(require_admin)])
def update_weather(weather_id: int, body: WeatherUpdate, db: Session = Depends(get_db)):
    w = _get(db, weather_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(w, field, value)
    db.commit()
    db.refresh(w)
    return w


@router.delete("/{weather_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
def delete_weather(weather_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, weather_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
