from fastapi import APIRouter, HTTPException
from app.core.logger import get_log_metrics

router = APIRouter()

@router.get("/metrics")
async def log_metrics():
    """
    Get current logging metrics:
    - Log directory size
    - File count
    - Errors in last hour
    """
    try:
        return get_log_metrics()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
