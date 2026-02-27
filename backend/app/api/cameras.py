from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.database import get_db
from app.models.models import Camera
from pydantic import BaseModel

router = APIRouter()

class CameraCreate(BaseModel):
    name: str
    rtsp_url: str
    location: str | None = None

@router.post("/")
async def create_camera(cam: CameraCreate, db: AsyncSession = Depends(get_db)):
    new_cam = Camera(name=cam.name, rtsp_url=cam.rtsp_url, location=cam.location)
    db.add(new_cam)
    await db.commit()
    await db.refresh(new_cam)
    return new_cam

@router.get("/")
async def list_cameras(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Camera))
    return result.scalars().all()

@router.get("/{camera_id}")
async def get_camera(camera_id: int, db: AsyncSession = Depends(get_db)):
    cam = await db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    return cam
