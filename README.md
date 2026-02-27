# Home VMS - Smart Video Management System

Production-ready, CPU-optimized Video Management System for home use (2-8 cameras) with AI capabilities.

## 🚀 Возможности

*   **Core VMS**: Поддержка RTSP/ONVIF, запись H.264/H.265, архив 14 дней, управление хранилищем.
*   **AI Analytics**: YOLOv8 (CPU-optimized), трекинг объектов (SORT), пересечение зон, детекция праздношатания.
*   **Intelligence Layer**:
    *   **LM Studio Integration**: Генерация описаний событий, ежедневные отчеты, интерпретация голосовых команд.
    *   **Semantic Search**: Поиск событий по текстовому описанию (например, "человек в красной куртке у гаража").
    *   **Voice Control**: Голосовое управление через Whisper.
*   **Logging & Monitoring**: Централизованное логирование с ротацией, сжатием и метриками.
*   **Infrastructure**: Docker Compose, PostgreSQL + pgvector, Redis, Nginx.

## 📋 Требования

*   **OS**: Windows (с WSL2), Linux или macOS.
*   **Docker**: Docker Desktop или Docker Engine + Docker Compose.
*   **Hardware**: 16GB+ RAM (32GB для 6-8 камер). Поддерживается работа только на CPU.
*   **LM Studio**: Установлен на хост-машине (для AI-функций).

## 🛠️ Установка и Настройка

### 1. Клонирование и подготовка

```bash
# Клонировать репозиторий
git clone <repo_url>
cd home_vms

# Создать файл конфигурации
# (Windows PowerShell)
Copy-Item .env .env.local
# (Linux/macOS)
cp .env .env.local
```

### 2. Настройка окружения (.env)

Откройте файл `.env` и настройте параметры под вашу среду. Основные настройки:

```ini
# База данных
POSTGRES_USER=user
POSTGRES_PASSWORD=password
POSTGRES_DB=vms

# URL сервисов (внутри Docker сети)
AI_SERVICE_URL=http://ai_service:8001
OLLAMA_HOST=http://ollama:11434

# Настройки логирования
LOG_LEVEL=INFO
LOG_MAX_FILE_SIZE_MB=50
LOG_BACKUP_COUNT=5

# Интеграция с LM Studio
LLM_PROVIDER=lmstudio
LLM_BASE_URL=http://host.docker.internal:1234/v1  # Для доступа к хосту из Docker
LLM_ENABLED=True
```

### 3. Настройка LM Studio (на хосте)

Для работы интеллектуальных функций (описания, отчеты) требуется LM Studio:

1.  Скачайте и установите [LM Studio](https://lmstudio.ai/).
2.  Загрузите легкую модель (рекомендуется `Mistral 7B Instruct` или `Phi-3`).
3.  Перейдите на вкладку **Local Server** (иконка с двусторонней стрелкой).
4.  Запустите сервер на порту `1234`.
5.  Убедитесь, что сервер доступен.

### 4. Запуск системы

Запустите все сервисы одной командой:

```bash
docker-compose up -d --build
```

Эта команда соберет Docker-образы и запустит контейнеры в фоновом режиме.

## 🖥️ Использование

### Веб-интерфейс

После запуска откройте браузер:
*   **Dashboard**: `http://localhost` (Просмотр камер в реальном времени)

### API Документация (Swagger UI)

*   **Backend API**: `http://localhost:8000/docs`
    *   Управление камерами, зонами, пользователями.
    *   Просмотр логов и статуса системы.
*   **AI Service API**: `http://localhost:8001/docs`
    *   Метрики детекции, управление мониторингом.

### Добавление камеры (пример через API)

1.  Откройте `http://localhost:8000/docs`.
2.  Найдите раздел `Cameras` -> `POST /api/v1/cameras/`.
3.  Нажмите **Try it out** и введите данные:
    ```json
    {
      "name": "Front Door",
      "rtsp_url": "rtsp://user:pass@192.168.1.100:554/stream1",
      "location": "Entrance"
    }
    ```
4.  Нажмите **Execute**.
5.  Запустите стрим через `Streams` -> `POST /api/v1/streams/{camera_id}/start`.

## 📂 Структура проекта

```text
home_vms/
├── .env                       # Конфигурация
├── docker-compose.yml         # Описание сервисов
├── ai_service/                # Сервис компьютерного зрения (YOLO, Tracking)
├── backend/                   # Основной API (FastAPI, DB, Logic)
├── frontend/                  # Веб-интерфейс (HTML/JS Player)
├── nginx/                     # Прокси-сервер и раздача HLS
├── storage/                   # Данные (видео, логи, база)
│   ├── hls/                   # HLS сегменты для стриминга
│   ├── recordings/            # Архив записей
│   ├── snapshots/             # Снапшоты событий
│   └── logs/                  # Логи системы
└── tests/                     # Автотесты
```

## 🔧 Разработка и Тестирование

### Запуск тестов

Тесты запускаются внутри контейнера backend:

```bash
# Unit-тесты
docker-compose exec backend pytest tests/unit

# Integration-тесты
docker-compose exec backend pytest tests/integration
```

### Просмотр логов

Логи пишутся в файлы в `storage/logs/` и дублируются в stdout Docker:

```bash
# Логи backend
docker-compose logs -f backend

# Логи AI сервиса
docker-compose logs -f ai_service
```

## ❓ Устранение неполадок

**1. LM Studio недоступен**
*   Ошибка: `LLM Bridge unavailable (fallback mode enabled)`
*   Решение: Проверьте, что сервер LM Studio запущен на порту 1234. Если вы на Linux, возможно, потребуется настройка `host.docker.internal` (добавьте `--add-host=host.docker.internal:host-gateway` в docker run, но в docker-compose это уже настроено).

**2. Высокая нагрузка на CPU**
*   Решение: В `backend/app/services/stream_manager.py` уменьшите FPS для AI анализа (параметр `-vf fps=1`).

**3. Не показывает видео в браузере**
*   Решение: Убедитесь, что поток камеры (RTSP) кодирован в H.264. H.265 может не воспроизводиться в некоторых браузерах без перекодирования (которое отключено для экономии CPU).
