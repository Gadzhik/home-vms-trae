from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.database import get_db
from app.models.models import Zone, Camera
from pydantic import BaseModel
from app.services.stream_manager import stream_manager
from typing import List

router = APIRouter()

class ZoneCreate(BaseModel):
    camera_id: int
    name: str
    polygon: List[List[float]] # [[x,y], [x,y]] normalized 0-1
    type: str # intrusion, loitering

@router.post("/")
async def create_zone(zone: ZoneCreate, db: AsyncSession = Depends(get_db)):
    # Validate camera
    cam = await db.get(Camera, zone.camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")

    new_zone = Zone(
        camera_id=zone.camera_id,
        name=zone.name,
        polygon=zone.polygon,
        type=zone.type
    )
    db.add(new_zone)
    await db.commit()
    await db.refresh(new_zone)
    
    # Update AI service with new config if stream is running
    # This requires restarting the monitor or sending a config update. 
    # For simplicity, we restart monitor if running.
    # TODO: Implement dynamic config update
    
    return new_zone

@router.get("/")
async def list_zones(camera_id: int | None = None, db: AsyncSession = Depends(get_db)):
    stmt = select(Zone)
    if camera_id:
        stmt = stmt.where(Zone.camera_id == camera_id)
    result = await db.execute(stmt)
    return result.scalars().all()

@router.delete("/{zone_id}")
async def delete_zone(zone_id: int, db: AsyncSession = Depends(get_db)):
    zone = await db.get(Zone, zone_id)
    if not zone:
        raise HTTPException(status_code=404, detail="Zone not found")
    
    await db.delete(zone)
    await db.commit()
    return {"status": "deleted"}
