from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, text
from app.db.database import get_db
from app.models.models import Event, EventEmbedding, Camera
from app.core.config import settings
import httpx
from datetime import datetime, timedelta
from typing import List, Optional

router = APIRouter()

@router.get("/search")
async def search_events(
    query: str,
    db: AsyncSession = Depends(get_db),
    limit: int = 10
):
    """Semantic search for events using CLIP embeddings"""
    
    # 1. Get embedding for query text from AI Service
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{settings.AI_SERVICE_URL}/embed_text",
                json={"text": query},
                timeout=5.0
            )
            embedding = resp.json().get("embedding")
    except Exception as e:
        raise HTTPException(status_code=503, detail="AI Service unavailable")

    if not embedding:
        raise HTTPException(status_code=500, detail="Failed to embed query")

    # 2. Search in DB using pgvector
    # We select events ordered by cosine distance (embedding <-> vector)
    stmt = (
        select(Event)
        .join(EventEmbedding)
        .order_by(EventEmbedding.embedding.l2_distance(embedding)) # Or cosine_distance
        .limit(limit)
    )
    
    result = await db.execute(stmt)
    events = result.scalars().all()
    
    return events

@router.get("/stats")
async def get_stats(
    date: str = Query(default=datetime.now().strftime("%Y-%m-%d")), # YYYY-MM-DD
    db: AsyncSession = Depends(get_db)
):
    """Daily stats"""
    start_dt = datetime.strptime(date, "%Y-%m-%d")
    end_dt = start_dt + timedelta(days=1)
    
    stmt = (
        select(Event.type, func.count(Event.id))
        .where(Event.timestamp >= start_dt, Event.timestamp < end_dt)
        .group_by(Event.type)
    )
    
    result = await db.execute(stmt)
    stats = {row[0]: row[1] for row in result.all()}
    
    return {"date": date, "stats": stats}

@router.get("/latest")
async def get_latest_events(
    limit: int = 10,
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Event).order_by(desc(Event.timestamp)).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()
