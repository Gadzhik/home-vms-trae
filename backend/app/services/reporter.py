import asyncio
from datetime import datetime, timedelta
from app.db.database import SessionLocal
from app.models.models import Event, Camera
from app.services.llm_bridge import llm_bridge
from sqlalchemy import select, func
import logging

logger = logging.getLogger("reporter")

async def generate_daily_report():
    today = datetime.now().date()
    yesterday = today - timedelta(days=1)
    
    logger.info(f"Generating report for {yesterday}")
    
    async with SessionLocal() as session:
        # 1. Total events
        stmt = select(func.count(Event.id)).where(func.date(Event.timestamp) == yesterday)
        total_events = (await session.execute(stmt)).scalar()
        
        # 2. Events per camera
        stmt = select(Event.camera_id, func.count(Event.id)).where(func.date(Event.timestamp) == yesterday).group_by(Event.camera_id)
        events_by_cam = (await session.execute(stmt)).all()
        
        # 3. Events by type
        stmt = select(Event.type, func.count(Event.id)).where(func.date(Event.timestamp) == yesterday).group_by(Event.type)
        events_by_type = (await session.execute(stmt)).all()
        
        stats_text = f"Daily Report for {yesterday}:\n"
        stats_text += f"Total Events: {total_events}\n\n"
        
        stats_text += "By Camera:\n"
        for cam_id, count in events_by_cam:
            stats_text += f"- Camera {cam_id}: {count}\n"
            
        stats_text += "\nBy Type:\n"
        for ev_type, count in events_by_type:
            stats_text += f"- {ev_type}: {count}\n"
            
        # 4. Use LLM to generate summary
        report_summary = await llm_bridge.generate_daily_report(stats_text)
        
        final_report = f"{stats_text}\n\nAnalysis:\n{report_summary}"
        
        # TODO: Save report to DB or Send via Email/Telegram
        logger.info(final_report)
        return final_report

async def report_scheduler():
    while True:
        now = datetime.now()
        # Run at 08:00 AM
        if now.hour == 8 and now.minute == 0:
            await generate_daily_report()
            await asyncio.sleep(61) # Prevent double run
        await asyncio.sleep(60)
