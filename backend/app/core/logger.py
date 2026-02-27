import os
import glob
import gzip
import shutil
import logging
from logging.handlers import RotatingFileHandler
from app.core.config import settings
import time
from datetime import datetime, timedelta

class CompressedRotatingFileHandler(RotatingFileHandler):
    """
    Handler that rotates logs based on size and compresses them (.gz).
    It also enforces a total directory size limit by deleting oldest archives.
    """
    def __init__(self, filename, maxBytes=0, backupCount=0, encoding=None, delay=False):
        super().__init__(filename, maxBytes=maxBytes, backupCount=backupCount, encoding=encoding, delay=delay)
        self.max_total_size = settings.LOG_MAX_TOTAL_SIZE_MB * 1024 * 1024

    def doRollover(self):
        """
        Do a rollover, as described in __init__().
        """
        if self.stream:
            self.stream.close()
            self.stream = None
            
        if self.backupCount > 0:
            for i in range(self.backupCount - 1, 0, -1):
                sfn = self.rotation_filename(f"{self.baseFilename}.{i}.gz")
                dfn = self.rotation_filename(f"{self.baseFilename}.{i+1}.gz")
                if os.path.exists(sfn):
                    if os.path.exists(dfn):
                        os.remove(dfn)
                    os.rename(sfn, dfn)
            
            dfn = self.rotation_filename(f"{self.baseFilename}.1.gz")
            if os.path.exists(dfn):
                os.remove(dfn)
            
            # Compress the current log file
            with open(self.baseFilename, 'rb') as f_in:
                with gzip.open(dfn, 'wb') as f_out:
                    shutil.copyfileobj(f_in, f_out)
            
            # Truncate current file
            open(self.baseFilename, 'w').close()

        # Enforce total directory size limit
        if settings.LOG_DELETE_OLDEST:
            self._cleanup_old_logs()

        if not self.delay:
            self.stream = self._open()

    def _cleanup_old_logs(self):
        """
        Check total size of all .gz files in the log directory.
        If exceeded, delete oldest files.
        """
        log_dir = os.path.dirname(self.baseFilename)
        # Get all .gz files
        files = glob.glob(os.path.join(log_dir, "*.gz"))
        
        total_size = sum(os.path.getsize(f) for f in files)
        
        if total_size > self.max_total_size:
            # Sort by mtime (oldest first)
            files.sort(key=os.path.getmtime)
            
            for f in files:
                try:
                    size = os.path.getsize(f)
                    os.remove(f)
                    total_size -= size
                    if total_size <= self.max_total_size:
                        break
                except OSError:
                    pass

class ErrorCounterHandler(logging.Handler):
    """
    Counts errors in the last hour.
    """
    def __init__(self):
        super().__init__()
        self.errors = []
        self.level = logging.ERROR

    def emit(self, record):
        now = time.time()
        self.errors.append(now)
        # Cleanup old errors (> 1 hour)
        self.errors = [t for t in self.errors if now - t <= 3600]

    def get_error_count(self):
        now = time.time()
        # Cleanup old errors (> 1 hour) on read
        self.errors = [t for t in self.errors if now - t <= 3600]
        return len(self.errors)

# Global error counter instance
error_counter = ErrorCounterHandler()

def setup_logging(service_name: str):
    """
    Setup logging for the service.
    Separates logs into {service_name}.log, system.log, error.log
    """
    log_dir = settings.LOG_DIR
    os.makedirs(log_dir, exist_ok=True)
    
    # Formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    root_logger = logging.getLogger()
    root_logger.setLevel(settings.LOG_LEVEL)
    
    # Clear existing handlers
    root_logger.handlers = []

    # 1. Console Handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # 2. Service Log (backend.log or ai.log)
    service_log_file = os.path.join(log_dir, f"{service_name}.log")
    service_handler = CompressedRotatingFileHandler(
        service_log_file,
        maxBytes=settings.LOG_MAX_FILE_SIZE_MB * 1024 * 1024,
        backupCount=settings.LOG_BACKUP_COUNT
    )
    service_handler.setFormatter(formatter)
    service_handler.setLevel(logging.INFO)
    root_logger.addHandler(service_handler)
    
    # 3. Error Log (separate file for errors)
    error_log_file = os.path.join(log_dir, "error.log")
    error_handler = CompressedRotatingFileHandler(
        error_log_file,
        maxBytes=settings.LOG_MAX_FILE_SIZE_MB * 1024 * 1024,
        backupCount=settings.LOG_BACKUP_COUNT
    )
    error_handler.setFormatter(formatter)
    error_handler.setLevel(logging.ERROR)
    root_logger.addHandler(error_handler)

    # 4. Error Counter
    root_logger.addHandler(error_counter)

    # 5. Specific Loggers (Audit, Security)
    # These should be retrieved via logging.getLogger("audit") in code
    audit_logger = logging.getLogger("audit")
    audit_logger.propagate = False # Don't duplicate to root
    audit_file = os.path.join(log_dir, "audit.log")
    audit_handler = CompressedRotatingFileHandler(
        audit_file,
        maxBytes=settings.LOG_MAX_FILE_SIZE_MB * 1024 * 1024,
        backupCount=settings.LOG_BACKUP_COUNT
    )
    audit_handler.setFormatter(formatter)
    audit_logger.addHandler(audit_handler)
    
    security_logger = logging.getLogger("security")
    security_logger.propagate = False
    sec_file = os.path.join(log_dir, "security.log")
    sec_handler = CompressedRotatingFileHandler(
        sec_file,
        maxBytes=settings.LOG_MAX_FILE_SIZE_MB * 1024 * 1024,
        backupCount=settings.LOG_BACKUP_COUNT
    )
    sec_handler.setFormatter(formatter)
    security_logger.addHandler(sec_handler)

    logging.info(f"Logging initialized for {service_name}")

def get_log_metrics():
    """
    Return current log directory metrics
    """
    log_dir = settings.LOG_DIR
    files = glob.glob(os.path.join(log_dir, "*"))
    total_size = sum(os.path.getsize(f) for f in files)
    
    return {
        "log_dir": log_dir,
        "total_size_bytes": total_size,
        "total_size_mb": round(total_size / (1024 * 1024), 2),
        "file_count": len(files),
        "files": [os.path.basename(f) for f in files],
        "errors_last_hour": error_counter.get_error_count()
    }
