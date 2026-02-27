import asyncio
import json
import logging
import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.database import SessionLocal
from app.models.models import Event, EventEmbedding, Zone
from app.core.config import settings
from app.services.llm_bridge import llm_bridge
import httpx
import base64
from datetime import datetime

logger = logging.getLogger(__name__)

async def process_event(event_data: dict):
    logger.info(f"Processing event: {event_data}")
    
    async with SessionLocal() as session:
        try:
            # 1. Generate Description via LLM Bridge
            description = await llm_bridge.generate_event_description(event_data)
            
            # 2. Generate Embedding via LLM Bridge (if not provided by AI service)
            # AI Service provides CLIP embedding (image-text aligned)
            # LLM Bridge provides Text embedding (for semantic search over descriptions)
            # We should probably store BOTH or choose one.
            # User requirement: "Generate embeddings for: events... Store in PostgreSQL + pgvector"
            # If AI service sends 'embedding', it's CLIP image embedding.
            # If we want text search, we might want text embedding of description.
            # Let's prioritize AI service embedding if available (image based), 
            # otherwise generate text embedding from description.
            
            embedding = event_data.get('embedding')
            if not embedding:
                embedding = await llm_bridge.generate_embedding(description)

            # 3. Create Event
            # Convert timestamp string to datetime if needed
            ts = event_data['timestamp']
            if isinstance(ts, str):
                try:
                    ts = datetime.fromisoformat(ts)
                except ValueError:
                    ts = datetime.now()

            new_event = Event(
                camera_id=event_data['camera_id'],
                type=event_data['type'],
                timestamp=ts,
                snapshot_path=event_data.get('snapshot_path', ''),
                description=description,
                details=event_data.get('details', {})
            )
            
            # Add Zone info if present
            if 'zone_id' in event_data:
                new_event.zone_id = event_data['zone_id']

            session.add(new_event)
            await session.flush() # Get ID
            
            # 4. Save Embedding
            if embedding:
                # Ensure embedding is list of floats
                if isinstance(embedding, str):
                    embedding = json.loads(embedding)
                
                emb_obj = EventEmbedding(
                    event_id=new_event.id,
                    embedding=embedding
                )
                session.add(emb_obj)
            
            await session.commit()
            logger.info(f"Event {new_event.id} saved. Desc: {description[:50]}...")
            
        except Exception as e:
            logger.error(f"Error saving event: {e}", exc_info=True)
            await session.rollback()

async def event_listener():
    r = redis.from_url(settings.REDIS_URL, encoding="utf-8", decode_responses=True)
    async with r.pubsub() as pubsub:
        await pubsub.subscribe("events")
        logger.info("Started Event Listener")
        
        try:
            async for message in pubsub.listen():
                if message['type'] == 'message':
                    try:
                        data = json.loads(message['data'])
                        # Offload to background task to not block listener
                        asyncio.create_task(process_event(data))
                    except json.JSONDecodeError:
                        logger.error(f"Invalid JSON in event: {message['data']}")
        except Exception as e:
            logger.error(f"Redis listener error: {e}")

