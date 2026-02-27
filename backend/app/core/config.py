from pydantic_settings import BaseSettings, SettingsConfigDict
import os

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str
    REDIS_URL: str
    SECRET_KEY: str
    STORAGE_PATH: str = "/app/storage"
    
    # AI Service
    AI_SERVICE_URL: str = "http://ai_service:8001"
    OLLAMA_HOST: str = "http://ollama:11434"

    # Logging
    LOG_DIR: str = "/app/storage/logs"
    LOG_MAX_FILE_SIZE_MB: int = 50
    LOG_BACKUP_COUNT: int = 10
    LOG_COMPRESS: bool = True
    LOG_MAX_TOTAL_SIZE_MB: int = 2048
    LOG_LEVEL: str = "INFO"
    LOG_DELETE_OLDEST: bool = True
    
    # LLM (LM Studio)
    LLM_PROVIDER: str = "lmstudio"
    LLM_BASE_URL: str = "http://host.docker.internal:1234/v1"
    LLM_MODEL: str = "local-model" # Default in LM Studio often doesn't matter, but good to set
    LLM_TIMEOUT: int = 30 # Seconds
    LLM_ENABLED: bool = True
    
settings = Settings()
os.makedirs(settings.LOG_DIR, exist_ok=True)
