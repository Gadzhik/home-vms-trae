import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.stream_manager import StreamManager
from app.services.cleaner import StorageCleaner
from app.services.reporter import generate_daily_report

# Unit Tests for Stream Manager
@pytest.mark.asyncio
async def test_stream_manager_start():
    with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as mock_exec:
        # Create a mock process
        mock_process = MagicMock()
        mock_process.pid = 12345
        mock_process.returncode = None
        mock_exec.return_value = mock_process
        
        manager = StreamManager()
        
        # Mock http client
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value.status_code = 200
            
            # Mock DB - Patch the SOURCE because it is imported locally
            with patch("app.db.database.SessionLocal") as mock_session:
                 # Mock session execute/scalars/all
                 mock_result = MagicMock()
                 # Use explicit mock objects for chain
                 mock_scalars = MagicMock()
                 mock_scalars.all.return_value = []
                 mock_result.scalars.return_value = mock_scalars
                 
                 mock_session.return_value.__aenter__.return_value.execute.return_value = mock_result
                 
                 await manager.start_stream(1, "rtsp://test")
                 
        assert 1 in manager.streams
        assert 1 in manager.stream_configs
        assert manager.stream_configs[1] == "rtsp://test"
        mock_exec.assert_called_once()

@pytest.mark.asyncio
async def test_stream_monitor_restart():
    """Test that monitor restarts dead streams"""
    manager = StreamManager()
    
    # Setup a dead stream
    mock_process = MagicMock()
    mock_process.returncode = 1 # Dead
    mock_process.pid = 12345
    
    manager.streams[1] = mock_process
    manager.stream_configs[1] = "rtsp://test"
    
    # Mock start_stream to verify it gets called
    with patch.object(manager, 'start_stream', new_callable=AsyncMock) as mock_start:
        
        # We need asyncio.sleep to return None first (for restart delay) 
        # then raise CancelledError (to break loop)
        async def sleep_side_effect(seconds):
            if seconds == 2: # The restart delay
                return None
            raise asyncio.CancelledError("Stop loop")
            
        with patch("asyncio.sleep", side_effect=sleep_side_effect):
            try:
                await manager.monitor_streams()
            except asyncio.CancelledError:
                pass
        
        # Verify start_stream was called
        mock_start.assert_called_with(1, "rtsp://test")

# Unit Test for Cleaner logic
@pytest.mark.asyncio
async def test_cleaner_logic():
    cleaner = StorageCleaner()
    # Mock os.remove, os.walk, psutil, os.path.exists
    with patch("os.remove") as mock_remove, \
         patch("os.path.exists") as mock_exists, \
         patch("psutil.disk_usage") as mock_disk, \
         patch("app.services.cleaner.SessionLocal") as mock_session: # Patch local import
         
         mock_disk.return_value.percent = 90 # Trigger cleanup
         mock_exists.return_value = True # File exists
         
         # Mock DB result
         mock_result = MagicMock()
         mock_scalars = MagicMock()
         mock_rec = MagicMock()
         mock_rec.file_path = "/tmp/old.mp4"
         mock_scalars.all.return_value = [mock_rec]
         mock_result.scalars.return_value = mock_scalars
         
         mock_session.return_value.__aenter__.return_value.execute.return_value = mock_result
         
         await cleaner.clean()
         
         # Should call remove since usage > 85%
         mock_remove.assert_called()

# Unit Test for Reporter
@pytest.mark.asyncio
async def test_reporter():
    # Patch local import in reporter.py
    with patch("app.services.reporter.SessionLocal") as mock_session:
        mock_execute = AsyncMock()
        mock_session.return_value.__aenter__.return_value.execute = mock_execute
        
        # Mock returns
        mock_result = MagicMock()
        mock_execute.return_value = mock_result
        
        # scalar() for total events
        mock_result.scalar.return_value = 100
        # all() for other queries. 
        mock_result.all.return_value = []
        
        # Mock LLM bridge (since reporter uses it)
        with patch("app.services.llm_bridge.llm_bridge.generate_daily_report", new_callable=AsyncMock) as mock_llm:
             mock_llm.return_value = "Daily Summary: 100 events."
             
             report = await generate_daily_report()
             assert "Daily Summary" in report
