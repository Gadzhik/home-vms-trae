import asyncio
import logging
import time
import json
from typing import Optional, List, Dict, Any
from openai import AsyncOpenAI, APIError, APITimeoutError
from app.core.config import settings

logger = logging.getLogger("backend")

class LLMBridge:
    def __init__(self):
        self.enabled = settings.LLM_ENABLED
        self.base_url = settings.LLM_BASE_URL
        self.model = settings.LLM_MODEL
        self.timeout = settings.LLM_TIMEOUT
        
        self.client: Optional[AsyncOpenAI] = None
        self.lock = asyncio.Lock()
        self.last_call_time = 0
        self.rate_limit_seconds = 5.0
        
        # Cache for embeddings: text -> embedding
        # In a real app, use Redis or a proper LRU cache
        self._embedding_cache: Dict[str, List[float]] = {} 
        self._cache_size = 1000

        if self.enabled:
            try:
                self.client = AsyncOpenAI(
                    base_url=self.base_url,
                    api_key="lm-studio" # Not used by local LM Studio usually
                )
                logger.info(f"LLM Bridge initialized with {self.base_url}")
            except Exception as e:
                logger.error(f"Failed to initialize LLM client: {e}")
                self.enabled = False

    async def health_check(self) -> bool:
        if not self.enabled or not self.client:
            return False
        
        try:
            # List models is a cheap way to check availability
            async with asyncio.timeout(5):
                await self.client.models.list()
            return True
        except Exception as e:
            logger.warning(f"LLM Health Check failed: {e}")
            return False

    async def _wait_for_rate_limit(self):
        async with self.lock:
            now = time.time()
            diff = now - self.last_call_time
            if diff < self.rate_limit_seconds:
                wait_time = self.rate_limit_seconds - diff
                logger.debug(f"LLM Rate limit: waiting {wait_time:.2f}s")
                await asyncio.sleep(wait_time)
            self.last_call_time = time.time()

    async def generate_event_description(self, event_data: Dict[str, Any]) -> str:
        """
        Generate a human-readable description for an event JSON.
        """
        if not self.enabled or not self.client:
            return self._fallback_description(event_data)

        # Prepare prompt
        prompt = f"""
        Describe this security event in 1 short sentence (Russian).
        Event Data: {json.dumps(event_data, ensure_ascii=False)}
        """

        try:
            await self._wait_for_rate_limit()
            
            start_time = time.time()
            async with asyncio.timeout(self.timeout):
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": "You are a security assistant. Be concise."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.7,
                    max_tokens=100
                )
            duration = time.time() - start_time
            logger.info(f"LLM generate_event_description took {duration:.2f}s")
            
            content = response.choices[0].message.content.strip()
            return content

        except (APIError, APITimeoutError, asyncio.TimeoutError) as e:
            logger.error(f"LLM Error (description): {e}")
            return self._fallback_description(event_data)
        except Exception as e:
            logger.error(f"LLM Unexpected Error: {e}")
            return self._fallback_description(event_data)

    def _fallback_description(self, event_data: Dict[str, Any]) -> str:
        label = event_data.get("label", "unknown")
        score = event_data.get("score", 0.0)
        return f"Обнаружен объект {label} ({score:.2f})"

    async def generate_embedding(self, text: str) -> Optional[List[float]]:
        """
        Generate embedding for text.
        Returns None if failed.
        """
        if not self.enabled or not self.client:
            return None
            
        if text in self._embedding_cache:
            return self._embedding_cache[text]

        try:
            await self._wait_for_rate_limit()
            
            start_time = time.time()
            async with asyncio.timeout(self.timeout):
                response = await self.client.embeddings.create(
                    model=self.model,
                    input=text
                )
            duration = time.time() - start_time
            logger.info(f"LLM generate_embedding took {duration:.2f}s")
            
            embedding = response.data[0].embedding
            
            # Simple cache management
            if len(self._embedding_cache) >= self._cache_size:
                self._embedding_cache.pop(next(iter(self._embedding_cache)))
            self._embedding_cache[text] = embedding
            
            return embedding

        except Exception as e:
            logger.error(f"LLM Error (embedding): {e}")
            return None

    async def generate_daily_report(self, stats: str) -> str:
        """
        Generate a daily report based on stats text.
        """
        if not self.enabled or not self.client:
            return f"LLM недоступен. Статистика:\n{stats}"

        prompt = f"""
        Analyze this daily security report and provide a summary in Russian.
        Highlight anomalies or important events.
        Stats:
        {stats}
        """

        try:
            await self._wait_for_rate_limit()
            async with asyncio.timeout(60): # Longer timeout for report
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": "You are a security analyst."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.5
                )
            return response.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"LLM Error (report): {e}")
            return f"Ошибка генерации отчета. Статистика:\n{stats}"

    async def interpret_voice_command(self, text: str) -> Dict[str, Any]:
        """
        Interpret voice command text into structured intent.
        """
        if not self.enabled or not self.client:
            # Fallback simple keyword matching
            if "покажи" in text.lower() and "камер" in text.lower():
                return {"intent": "show_camera", "camera_id": 1} # Default
            return {"intent": "unknown", "text": text}

        prompt = f"""
        Interpret this voice command for a VMS system.
        Available intents:
        - show_camera (args: camera_id)
        - search_events (args: query, time_range)
        - system_status
        
        Command: "{text}"
        
        Return ONLY JSON format: {{ "intent": "...", "args": {{...}} }}
        """

        try:
            await self._wait_for_rate_limit()
            async with asyncio.timeout(self.timeout):
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": "You are a command parser. Output JSON only."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.0
                )
            content = response.choices[0].message.content.strip()
            # Clean markdown if present
            if content.startswith("```json"):
                content = content[7:-3]
            elif content.startswith("```"):
                content = content[3:-3]
            
            return json.loads(content)
        except Exception as e:
            logger.error(f"LLM Error (voice): {e}")
            return {"intent": "unknown", "error": str(e)}

# Singleton instance
llm_bridge = LLMBridge()
