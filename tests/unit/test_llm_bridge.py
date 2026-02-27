import pytest
import pytest_asyncio
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.llm_bridge import LLMBridge, llm_bridge

# Mock OpenAI response
class MockChoice:
    def __init__(self, content):
        self.message = MagicMock()
        self.message.content = content

class MockResponse:
    def __init__(self, content):
        self.choices = [MockChoice(content)]

class MockEmbeddingResponse:
    def __init__(self, embedding):
        self.data = [MagicMock(embedding=embedding)]

@pytest.fixture
def mock_openai():
    with patch("app.services.llm_bridge.AsyncOpenAI") as mock:
        client_instance = AsyncMock()
        mock.return_value = client_instance
        yield client_instance

@pytest.mark.asyncio
async def test_health_check(mock_openai):
    bridge = LLMBridge()
    bridge.client = mock_openai
    
    # Success case
    mock_openai.models.list.return_value = "models"
    assert await bridge.health_check() is True
    
    # Failure case
    mock_openai.models.list.side_effect = Exception("Connection refused")
    assert await bridge.health_check() is False

@pytest.mark.asyncio
async def test_generate_event_description(mock_openai):
    bridge = LLMBridge()
    bridge.client = mock_openai
    bridge.rate_limit_seconds = 0 # Disable rate limit for test
    
    mock_openai.chat.completions.create.return_value = MockResponse("Person detected walking near garage")
    
    event = {"label": "person", "score": 0.85, "timestamp": "2023-01-01T12:00:00"}
    desc = await bridge.generate_event_description(event)
    
    assert desc == "Person detected walking near garage"
    mock_openai.chat.completions.create.assert_called_once()

@pytest.mark.asyncio
async def test_fallback_description():
    bridge = LLMBridge()
    bridge.enabled = False # Force fallback
    
    event = {"label": "car", "score": 0.95}
    desc = await bridge.generate_event_description(event)
    
    assert "Обнаружен объект car" in desc
    assert "0.95" in desc

@pytest.mark.asyncio
async def test_generate_embedding(mock_openai):
    bridge = LLMBridge()
    bridge.client = mock_openai
    bridge.rate_limit_seconds = 0
    
    expected_emb = [0.1, 0.2, 0.3]
    mock_openai.embeddings.create.return_value = MockEmbeddingResponse(expected_emb)
    
    emb = await bridge.generate_embedding("test text")
    
    assert emb == expected_emb
    # Check cache
    assert bridge._embedding_cache["test text"] == expected_emb
    
    # Second call should use cache
    mock_openai.embeddings.create.reset_mock()
    emb2 = await bridge.generate_embedding("test text")
    assert emb2 == expected_emb
    mock_openai.embeddings.create.assert_not_called()

@pytest.mark.asyncio
async def test_interpret_voice_command(mock_openai):
    bridge = LLMBridge()
    bridge.client = mock_openai
    bridge.rate_limit_seconds = 0
    
    json_resp = '{"intent": "show_camera", "args": {"camera_id": 1}}'
    mock_openai.chat.completions.create.return_value = MockResponse(json_resp)
    
    res = await bridge.interpret_voice_command("Show camera 1")
    
    assert res["intent"] == "show_camera"
    assert res["args"]["camera_id"] == 1

@pytest.mark.asyncio
async def test_rate_limit(mock_openai):
    bridge = LLMBridge()
    bridge.client = mock_openai
    bridge.rate_limit_seconds = 0.1 # Small delay
    
    mock_openai.chat.completions.create.return_value = MockResponse("ok")
    
    import time
    start = time.time()
    await bridge.generate_event_description({})
    await bridge.generate_event_description({})
    end = time.time()
    
    # Should take at least 0.1s
    assert end - start >= 0.1
