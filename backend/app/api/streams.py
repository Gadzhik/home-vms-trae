from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.database import get_db
from app.models.models import Camera
from app.services.stream_manager import stream_manager

router = APIRouter()

@router.post("/{camera_id}/start")
async def start_camera_stream(camera_id: int, db: AsyncSession = Depends(get_db)):
    cam = await db.get(Camera, camera_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    
    await stream_manager.start_stream(camera_id, cam.rtsp_url)
    return {"status": "starting", "camera_id": camera_id}

@router.post("/{camera_id}/stop")
async def stop_camera_stream(camera_id: int):
    await stream_manager.stop_stream(camera_id)
    return {"status": "stopping", "camera_id": camera_id}

@router.get("/")
async def list_active_streams():
    """Returns detailed status of all active streams."""
    return {"active_cameras": stream_manager.get_active_streams()}
