import os
import shutil
import time
import psutil
import logging
from datetime import datetime, timedelta
from app.core.config import settings
from app.db.database import SessionLocal
from app.models.models import Recording
from sqlalchemy import select, delete

logger = logging.getLogger("cleaner")

class StorageCleaner:
    def __init__(self):
        self.storage_path = settings.STORAGE_PATH
        self.max_usage_percent = 85
        self.max_age_days = 14
        
    async def clean(self):
        logger.info("Starting storage cleanup...")
        
        # 1. Age-based cleanup
        cutoff_date = datetime.now() - timedelta(days=self.max_age_days)
        
        # Get old recordings from DB
        async with SessionLocal() as session:
            stmt = select(Recording).where(Recording.start_time < cutoff_date)
            result = await session.execute(stmt)
            old_recordings = result.scalars().all()
            
            for rec in old_recordings:
                if rec.file_path and os.path.exists(rec.file_path):
                    try:
                        os.remove(rec.file_path)
                        logger.info(f"Deleted old file: {rec.file_path}")
                    except Exception as e:
                        logger.error(f"Failed to delete {rec.file_path}: {e}")
                
                await session.delete(rec)
            
            await session.commit()
            
        # 2. Disk usage cleanup
        usage = psutil.disk_usage(self.storage_path)
        if usage.percent > self.max_usage_percent:
            logger.warning(f"Disk usage {usage.percent}% > {self.max_usage_percent}%. Deleting oldest files.")
            
            # Delete until usage < 80%? Or just delete N oldest.
            # Simple strategy: Delete oldest 50 recordings
            async with SessionLocal() as session:
                stmt = select(Recording).order_by(Recording.start_time.asc()).limit(50)
                result = await session.execute(stmt)
                oldest = result.scalars().all()
                
                for rec in oldest:
                    if rec.file_path and os.path.exists(rec.file_path):
                         try:
                            os.remove(rec.file_path)
                            logger.info(f"Deleted for space: {rec.file_path}")
                         except Exception as e:
                            logger.error(f"Failed to delete {rec.file_path}: {e}")
                    await session.delete(rec)
                
                await session.commit()

        # 3. Clean empty directories
        for root, dirs, files in os.walk(self.storage_path, topdown=False):
            for name in dirs:
                d = os.path.join(root, name)
                if not os.listdir(d):
                    os.rmdir(d)
        
        logger.info("Cleanup finished.")

cleaner = StorageCleaner()

async def run_cleaner_loop():
    while True:
        try:
            await cleaner.clean()
        except Exception as e:
            logger.error(f"Cleaner error: {e}")
        
        # Sleep 1 hour
        await asyncio.sleep(3600)
