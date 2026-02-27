from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.database import get_db
from app.models.models import Recording

router = APIRouter()

@router.get("/")
async def list_recordings(camera_id: int | None = None, db: AsyncSession = Depends(get_db)):
    stmt = select(Recording).order_by(Recording.start_time.desc())
    if camera_id:
        stmt = stmt.where(Recording.camera_id == camera_id)
    
    result = await db.execute(stmt)
    return result.scalars().all()
