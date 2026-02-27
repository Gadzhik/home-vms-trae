from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api import cameras, users, recordings, streams, events, zones, voice, logs
from app.db.database import init_db
from app.services.event_consumer import event_listener
from app.services.cleaner import run_cleaner_loop
from app.services.reporter import report_scheduler
from app.services.llm_bridge import llm_bridge
from app.services.stream_manager import stream_manager
from app.core.logger import setup_logging
import asyncio
import logging

setup_logging("backend")
logger = logging.getLogger("backend")

app = FastAPI(
    title="Home VMS",
    description="Video Management System for Home Security",
    version="1.0.0",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For dev only
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routes
app.include_router(cameras.router, prefix="/api/v1/cameras", tags=["cameras"])
app.include_router(users.router, prefix="/api/v1/users", tags=["users"])
app.include_router(recordings.router, prefix="/api/v1/recordings", tags=["recordings"])
app.include_router(streams.router, prefix="/api/v1/streams", tags=["streams"])
app.include_router(events.router, prefix="/api/v1/events", tags=["events"])
app.include_router(zones.router, prefix="/api/v1/zones", tags=["zones"])
app.include_router(voice.router, prefix="/api/v1/voice", tags=["voice"])
app.include_router(logs.router, prefix="/api/v1/logs", tags=["logs"])

@app.on_event("startup")
async def on_startup():
    await init_db()
    # Check LLM Availability
    if await llm_bridge.health_check():
        logger.info("LLM Bridge is active and connected to LM Studio")
    else:
        logger.warning("LLM Bridge unavailable (fallback mode enabled)")
        
    # Start Redis Listener in background
    asyncio.create_task(event_listener())
    # Start Cleaner
    asyncio.create_task(run_cleaner_loop())
    # Start Reporter
    asyncio.create_task(report_scheduler())
    # Start Stream Monitor
    asyncio.create_task(stream_manager.monitor_streams())

@app.get("/health")
async def health_check():
    return {"status": "ok", "version": "1.0.0"}
