import os
import time
import shutil
import logging
import pytest
from unittest.mock import patch, MagicMock
from app.core.logger import CompressedRotatingFileHandler, ErrorCounterHandler, setup_logging, get_log_metrics
from app.core.config import settings

@pytest.fixture
def temp_log_dir():
    dir_path = "test_logs"
    os.makedirs(dir_path, exist_ok=True)
    yield dir_path
    logging.shutdown()
    if os.path.exists(dir_path):
        # Retry logic for Windows file locking
        for _ in range(3):
            try:
                shutil.rmtree(dir_path)
                break
            except OSError:
                time.sleep(0.1)

def test_error_counter():
    handler = ErrorCounterHandler()
    logger = logging.getLogger("test_error")
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    
    logger.error("Error 1")
    logger.error("Error 2")
    
    assert handler.get_error_count() == 2
    
    # Simulate time passing (mock time.time would be better, but for unit test simple check is ok)
    # We can't easily wait 1 hour, so we rely on logic check:
    handler.errors = [time.time() - 3601] # Inject old error
    assert handler.get_error_count() == 0

@patch("app.core.config.settings.LOG_DIR", "test_logs")
@patch("app.core.config.settings.LOG_MAX_FILE_SIZE_MB", 0.0001) # Small size for testing (~100 bytes)
@patch("app.core.config.settings.LOG_BACKUP_COUNT", 3)
@patch("app.core.config.settings.LOG_MAX_TOTAL_SIZE_MB", 0.0005) # ~500 bytes
def test_rotation_and_compression(temp_log_dir):
    # Setup
    log_file = os.path.join(temp_log_dir, "test.log")
    handler = CompressedRotatingFileHandler(log_file, maxBytes=100, backupCount=3)
    logger = logging.getLogger("test_rotation")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    
    # Write logs to trigger rotation
    for i in range(20):
        logger.info(f"Log line {i} " * 5) # ~60-70 bytes per line
    
    handler.close()
    
    # Check if files exist
    files = os.listdir(temp_log_dir)
    gz_files = [f for f in files if f.endswith(".gz")]
    
    assert len(gz_files) > 0, "Should have compressed files"
    assert os.path.exists(log_file), "Current log file should exist"

    # Check total size limit logic
    # We set max total size to 500 bytes.
    # If we wrote enough, some old gz files should be deleted.
    # Hard to test exact byte counts without precise control, but we can verify clean up runs
    
    # Let's verify content of a gz file
    import gzip
    with gzip.open(os.path.join(temp_log_dir, gz_files[0]), 'rt') as f:
        content = f.read()
        assert "Log line" in content

@patch("app.core.config.settings.LOG_DIR", "test_logs")
def test_setup_logging(temp_log_dir):
    setup_logging("test_service")
    
    assert os.path.exists(os.path.join(temp_log_dir, "test_service.log"))
    assert os.path.exists(os.path.join(temp_log_dir, "error.log"))
    
    metrics = get_log_metrics()
    assert metrics["log_dir"] == "test_logs"
    assert metrics["file_count"] >= 2
