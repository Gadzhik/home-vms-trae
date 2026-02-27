import cv2
import asyncio
import os
import json
import redis
import logging
import threading
import socket
import numpy as np
from fastapi import FastAPI, BackgroundTasks, HTTPException, UploadFile, File
from pydantic import BaseModel
from ultralytics import YOLO
from datetime import datetime
from sentence_transformers import SentenceTransformer
from PIL import Image
import io
from app.logic import SimpleTracker, ZoneMonitor
from app.logger import setup_logging, get_log_metrics
import whisper
import shutil

# Setup Logging
setup_logging("ai")
logger = logging.getLogger("ai_service")

# Config
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
STORAGE_PATH = "/app/storage"
SNAPSHOT_DIR = os.path.join(STORAGE_PATH, "snapshots")
os.makedirs(SNAPSHOT_DIR, exist_ok=True)

# Init Models (Lazy loading or startup)
# YOLOv8n is small and fast on CPU
yolo_model = YOLO("yolov8n.pt") 

# CLIP for semantic search (Image <-> Text)
clip_model = SentenceTransformer('clip-ViT-B-32')

# Whisper for Voice
# "tiny" or "base" is better for CPU only
whisper_model = whisper.load_model("tiny") 

app = FastAPI()

@app.get("/metrics")
async def log_metrics():
    """
    Get current logging metrics
    """
    return get_log_metrics()

r = redis.from_url(REDIS_URL)
active_monitors = {} # camera_id -> {"stop_event": Event, "thread": Thread, "zones": []}

class MonitorRequest(BaseModel):
    camera_id: int
    port: int
    zones: list = [] # List of zones config

class TextEmbedRequest(BaseModel):
    text: str

@app.post("/voice/transcribe")
async def transcribe_voice(file: UploadFile = File(...)):
    temp_path = f"/tmp/{file.filename}"
    try:
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Whisper inference
        result = whisper_model.transcribe(temp_path)
        text = result["text"]
        
        os.remove(temp_path)
        return {"text": text}
    except Exception as e:
        logger.error(f"Whisper error: {e}")
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise HTTPException(status_code=500, detail=str(e))

def process_stream_thread(camera_id: int, server_sock: socket.socket, zones_config: list, stop_event: threading.Event):
    logger.info(f"Starting monitor for Camera {camera_id}")
    
    # Initialize Tracker and Zone Monitor per camera
    tracker = SimpleTracker(max_age=5)
    zone_monitor = ZoneMonitor(zones_config)
    
    try:
        server_sock.settimeout(2.0)
    except Exception as e:
        logger.error(f"Failed to set timeout: {e}")
        return

    conn = None
    buffer = b""
    
    # Cooldown state per event type
    last_event_times = {} 
    COOLDOWN = 10 # Seconds

    try:
        while not stop_event.is_set():
            try:
                conn, addr = server_sock.accept()
                logger.info(f"Connection from {addr} for Camera {camera_id}")
                conn.settimeout(2.0)
                
                while not stop_event.is_set():
                    try:
                        data = conn.recv(16384)
                        if not data:
                            break
                        buffer += data
                        
                        while True:
                            # Find JPEG markers
                            start = buffer.find(b'\xff\xd8')
                            end = buffer.find(b'\xff\xd9')
                            
                            if start != -1 and end != -1 and end > start:
                                jpg_data = buffer[start:end+2]
                                buffer = buffer[end+2:]
                                
                                # Decode
                                nparr = np.frombuffer(jpg_data, np.uint8)
                                frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                                
                                if frame is None:
                                    continue
                                    
                                # Inference (YOLO)
                                results = yolo_model(frame, verbose=False, conf=0.4)
                                
                                detections = []
                                for result in results:
                                    for box in result.boxes:
                                        cls = int(box.cls[0])
                                        conf = float(box.conf[0])
                                        if cls == 0: # Person
                                            x1, y1, x2, y2 = box.xyxy[0].tolist()
                                            detections.append([x1, y1, x2, y2, conf, cls])

                                # Update Tracker
                                tracks = tracker.update(detections)
                                
                                # Process Tracks
                                for track in tracks:
                                    # Zone Logic
                                    zone_events = zone_monitor.check(track)
                                    for z_event in zone_events:
                                        publish_event(camera_id, z_event["type"], frame, {"zone": z_event["zone_name"]}, clip_model, r)

                                    # Speed Logic (Running)
                                    # if track.is_running():
                                    #    publish_event(camera_id, "running", frame, {"track_id": track.id}, clip_model, r)

                                    # Simple Detection Logic (if no zones)
                                    if not zones_config and track.age == 1: # New track
                                         publish_event(camera_id, "person", frame, {"confidence": 0.8}, clip_model, r)

                            else:
                                if len(buffer) > 1000000: buffer = b""
                                break
                                
                    except socket.timeout:
                        continue
                    except Exception as e:
                        logger.error(f"Error processing stream: {e}")
                        break
                
                if conn: conn.close()
                
            except socket.timeout:
                continue
            except Exception as e:
                logger.error(f"Socket accept error: {e}")
                
    finally:
        if conn: conn.close()
        server_sock.close()
        logger.info(f"Stopped monitor for Camera {camera_id}")

def publish_event(camera_id, type, frame, details, model, redis_conn):
    try:
        # Save Snapshot
        ts_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        rel_path = f"snapshots/{camera_id}_{ts_str}.jpg"
        full_path = os.path.join(STORAGE_PATH, rel_path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        cv2.imwrite(full_path, frame)
        
        # Generate Embedding
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb_frame)
        embedding = model.encode(pil_img).tolist()
        
        # Publish
        event_data = {
            "camera_id": camera_id,
            "type": type,
            "timestamp": datetime.now().isoformat(),
            "snapshot_path": rel_path,
            "details": details,
            "embedding": embedding
        }
        redis_conn.publish("events", json.dumps(event_data))
        logger.info(f"Event {type} published for Camera {camera_id}")
    except Exception as e:
        logger.error(f"Failed to publish event: {e}")

@app.post("/monitor/start")
def start_monitor(req: MonitorRequest, background_tasks: BackgroundTasks):
    if req.camera_id in active_monitors:
        return {"status": "already_running"}
    
    # Bind socket here to ensure it's ready before returning
    try:
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind(('0.0.0.0', req.port))
        server_sock.listen(1)
        logger.info(f"Bound port {req.port} for Camera {req.camera_id}")
    except Exception as e:
        logger.error(f"Failed to bind port {req.port}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to bind port: {e}")

    stop_event = threading.Event()
    t = threading.Thread(target=process_stream_thread, args=(req.camera_id, server_sock, req.zones, stop_event))
    t.daemon = True
    t.start()
    
    active_monitors[req.camera_id] = {"stop_event": stop_event, "thread": t}
    return {"status": "started", "camera_id": req.camera_id, "port": req.port}


@app.post("/monitor/stop")
def stop_monitor(req: MonitorRequest):
    if req.camera_id in active_monitors:
        active_monitors[req.camera_id]["stop_event"].set()
        # Thread will join eventually
        del active_monitors[req.camera_id]
        return {"status": "stopping"}
    return {"status": "not_running"}

class TextEmbedRequest(BaseModel):
    text: str

@app.post("/embed_text")
def embed_text(req: TextEmbedRequest):
    embedding = clip_model.encode(req.text).tolist()
    return {"embedding": embedding}

@app.get("/health")
def health():
    return {"status": "ok", "active_monitors": list(active_monitors.keys())}
