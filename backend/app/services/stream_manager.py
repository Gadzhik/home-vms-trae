import asyncio
import os
import signal
import logging
import httpx
from typing import Dict

logger = logging.getLogger(__name__)

class StreamManager:
    def __init__(self):
        self.streams: Dict[int, asyncio.subprocess.Process] = {}
        self.stream_configs: Dict[int, str] = {}  # Store RTSP URLs for restart
        self.hls_dir = "/app/storage/hls"
        self.rec_dir = "/app/storage/recordings"
        self.ai_service_url = os.getenv("AI_SERVICE_URL", "http://ai_service:8001")
        os.makedirs(self.hls_dir, exist_ok=True)
        os.makedirs(self.rec_dir, exist_ok=True)

    async def start_stream(self, camera_id: int, rtsp_url: str):
        # Check if stream is already running
        if camera_id in self.streams:
            process = self.streams[camera_id]
            if process.returncode is None:
                logger.warning(f"Stream {camera_id} already running")
                return
            else:
                # Process is dead, remove it
                del self.streams[camera_id]

        # Save config for auto-restart
        self.stream_configs[camera_id] = rtsp_url

        cam_hls_dir = os.path.join(self.hls_dir, str(camera_id))
        cam_rec_dir = os.path.join(self.rec_dir, str(camera_id))
        os.makedirs(cam_hls_dir, exist_ok=True)
        os.makedirs(cam_rec_dir, exist_ok=True)
        
        # 1. Get Camera Zones
        from app.db.database import SessionLocal
        from app.models.models import Zone
        from sqlalchemy import select
        
        zones_config = []
        async with SessionLocal() as session:
            result = await session.execute(select(Zone).where(Zone.camera_id == camera_id))
            zones = result.scalars().all()
            for z in zones:
                zones_config.append({
                    "id": z.id,
                    "name": z.name,
                    "polygon": z.polygon,
                    "type": z.type
                })

        # 2. Notify AI Service to start listening
        ai_port = 9000 + camera_id
        try:
            async with httpx.AsyncClient() as client:
                await client.post(
                    f"{self.ai_service_url}/monitor/start",
                    json={"camera_id": camera_id, "port": ai_port, "zones": zones_config}
                )
        except Exception as e:
            logger.error(f"Failed to notify AI service: {e}")
            # Continue anyway, AI might just be down

        # 3. Start FFmpeg
        # Inputs: RTSP
        # Outputs: 
        #   1. HLS (Live)
        #   2. Recording (Segmented MP4)
        #   3. AI Stream (MJPEG over TCP)
        
        cmd = [
            "ffmpeg",
            "-y",
            "-rtsp_transport", "tcp",
            "-i", rtsp_url,
            
            # --- Output 1: HLS Live ---
            "-map", "0:v", "-c:v", "copy",
            "-map", "0:a?", "-c:a", "copy", # Copy audio if exists
            "-hls_time", "4",
            "-hls_list_size", "5",
            "-hls_flags", "delete_segments",
            "-f", "hls",
            os.path.join(cam_hls_dir, "index.m3u8"),
            
            # --- Output 2: Recording ---
            "-map", "0:v", "-c:v", "copy",
            "-map", "0:a?", "-c:a", "copy",
            "-f", "segment",
            "-segment_time", "600", # 10 minutes
            "-segment_format", "mp4",
            "-reset_timestamps", "1",
            "-strftime", "1",
            os.path.join(cam_rec_dir, "%Y%m%d_%H%M%S.mp4"),
            
            # --- Output 3: AI Stream (Low FPS, Low Res) ---
            "-map", "0:v",
            "-vf", "fps=1,scale=640:-1",
            "-c:v", "mjpeg",
            "-f", "mjpeg",
            f"tcp://ai_service:{ai_port}" # Connect to AI service
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL
            )
            self.streams[camera_id] = process
            logger.info(f"Started stream for camera {camera_id} with PID {process.pid}")
        except Exception as e:
            logger.error(f"Failed to start stream {camera_id}: {e}")

    async def stop_stream(self, camera_id: int):
        # Notify AI service to stop
        try:
            async with httpx.AsyncClient() as client:
                await client.post(f"{self.ai_service_url}/monitor/stop", json={"camera_id": camera_id})
        except:
            pass
            
        # Remove from auto-restart config
        if camera_id in self.stream_configs:
            del self.stream_configs[camera_id]

        process = self.streams.get(camera_id)
        if process:
            try:
                process.terminate() # Better than send_signal
                try:
                    await asyncio.wait_for(process.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    process.kill()
                logger.info(f"Stopped stream {camera_id}")
            except Exception as e:
                logger.error(f"Error stopping stream {camera_id}: {e}")
            finally:
                if camera_id in self.streams:
                    del self.streams[camera_id]

    async def monitor_streams(self):
        """Background task to monitor and restart dead streams."""
        logger.info("Starting stream monitor loop")
        while True:
            try:
                # Check for dead processes
                for camera_id, process in list(self.streams.items()):
                    if process.returncode is not None:
                        logger.warning(f"Stream {camera_id} died with code {process.returncode}. Restarting...")
                        
                        # Clean up dead process reference
                        del self.streams[camera_id]
                        
                        # Check if we should restart
                        rtsp_url = self.stream_configs.get(camera_id)
                        if rtsp_url:
                            logger.info(f"Restarting stream {camera_id}")
                            # Avoid infinite restart loop if it crashes immediately
                            await asyncio.sleep(2) 
                            await self.start_stream(camera_id, rtsp_url)
                        else:
                            logger.warning(f"No config found for stream {camera_id}, cannot restart")
            except Exception as e:
                logger.error(f"Error in stream monitor: {e}")
            
            await asyncio.sleep(5)

    def get_active_streams(self):
        """Return list of active streams with details."""
        active = []
        for cam_id, process in self.streams.items():
            active.append({
                "camera_id": cam_id,
                "pid": process.pid,
                "returncode": process.returncode,
                "rtsp_url": self.stream_configs.get(cam_id, "unknown")
            })
        return active

stream_manager = StreamManager()
