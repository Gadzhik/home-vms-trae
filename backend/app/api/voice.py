import shutil
import os
import asyncio
from fastapi import APIRouter, UploadFile, File
from app.core.config import settings
import httpx
from app.services.llm_bridge import llm_bridge

router = APIRouter()

@router.post("/command")
async def voice_command(file: UploadFile = File(...)):
    # Save temp file
    temp_path = f"/tmp/{file.filename}"
    try:
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        # 1. Forward to AI Service for STT (Whisper)
        async with httpx.AsyncClient(timeout=30.0) as client:
            with open(temp_path, "rb") as f:
                content = f.read()
                files = {'file': (file.filename, content, file.content_type)}
                resp = await client.post(f"{settings.AI_SERVICE_URL}/voice/transcribe", files=files)
                
        if resp.status_code != 200:
             return {"error": "Transcription failed", "details": resp.text}
             
        text = resp.json().get("text", "")
        
        # 2. Interpret command via LLM Bridge
        intent_data = await llm_bridge.interpret_voice_command(text)
        
        return {
            "text": text,
            "intent": intent_data.get("intent"),
            "args": intent_data.get("args", {}),
            "raw_llm": intent_data
        }
        
    except Exception as e:
        return {"error": str(e)}
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
