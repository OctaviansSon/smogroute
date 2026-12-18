from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class District(Base):
    __tablename__ = "districts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)


class Reading(Base):
    """Hourly PM2.5 (µg/m³) for one district. Times are stored as naive UTC."""
    __tablename__ = "readings"
    __table_args__ = (UniqueConstraint("district_id", "observed_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    district_id: Mapped[int] = mapped_column(ForeignKey("districts.id", ondelete="CASCADE"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    pm25: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(50), default="manual")


class WeatherObs(Base):
    """Hourly weather for one district: wind (m/s) and temperature (°C). Naive UTC."""
    __tablename__ = "weather"
    __table_args__ = (UniqueConstraint("district_id", "observed_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    district_id: Mapped[int] = mapped_column(ForeignKey("districts.id", ondelete="CASCADE"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    wind_speed: Mapped[float] = mapped_column(Float)
    temperature: Mapped[float] = mapped_column(Float)


class Place(Base):
    """A trail / summit (kind='trail') or an air-quality district (kind='district')."""
    __tablename__ = "places"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    elevation_m: Mapped[float] = mapped_column(Float, default=0)
    kind: Mapped[str] = mapped_column(String(20), default="trail")


class Observation(Base):
    """One value from one source. Long format: any source, any variable."""
    __tablename__ = "observations"
    __table_args__ = (UniqueConstraint("place_id", "source", "variable", "observed_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    place_id: Mapped[int] = mapped_column(ForeignKey("places.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    variable: Mapped[str] = mapped_column(String(30))
    observed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(12))
    model_elevation_m: Mapped[float | None] = mapped_column(Float, default=None)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class IngestRun(Base):
    """One line per fetch attempt: feeds the /status page."""
    __tablename__ = "ingest_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    place_name: Mapped[str] = mapped_column(String(120), default="")
    ran_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    ok: Mapped[bool] = mapped_column(default=True)
    stored: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(String(400), default=None)
