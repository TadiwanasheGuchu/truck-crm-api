# app/routers/trip.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.trip import Trip, TripSegment
from app.schemas.trip import TripCreate, TripResponse, TripSegmentCreate, TripSegmentResponse

router = APIRouter(prefix="/trips", tags=["Trips"])


@router.post("/", response_model=TripResponse)
def create_trip(payload: TripCreate, db: Session = Depends(get_db)):
    trip = Trip(**payload.model_dump())
    db.add(trip)
    db.commit()
    db.refresh(trip)
    return trip


@router.get("/{trip_id}", response_model=TripResponse)
def get_trip(trip_id: int, db: Session = Depends(get_db)):
    trip = db.query(Trip).filter(Trip.id == trip_id).first()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


@router.post("/segments/", response_model=TripSegmentResponse)
def create_segment(payload: TripSegmentCreate, db: Session = Depends(get_db)):
    # Check trip exists
    trip = db.query(Trip).filter(Trip.id == payload.trip_id).first()
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")

    segment = TripSegment(**payload.model_dump())
    db.add(segment)
    db.commit()
    db.refresh(segment)
    return segment


@router.get("/{trip_id}/segments/", response_model=list[TripSegmentResponse])
def get_segments(trip_id: int, db: Session = Depends(get_db)):
    segments = db.query(TripSegment).filter(
        TripSegment.trip_id == trip_id).all()
    return segments
