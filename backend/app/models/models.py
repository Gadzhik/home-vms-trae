from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Boolean, BigInteger, JSON, text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector
from app.db.database import Base

class SoftDeleteMixin:
    is_deleted = Column(Boolean, default=False)
    deleted_at = Column(DateTime, nullable=True)

class TimestampMixin:
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

class User(Base, SoftDeleteMixin, TimestampMixin):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    password_hash = Column(String)
    role = Column(String, default="viewer")

class Camera(Base, SoftDeleteMixin, TimestampMixin):
    __tablename__ = "cameras"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    rtsp_url = Column(String)
    location = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    status = Column(String, default="offline")
    config = Column(JSON, default={}) # Resolution, fps, recording schedule

    recordings = relationship("Recording", back_populates="camera")
    events = relationship("Event", back_populates="camera")

class Recording(Base, SoftDeleteMixin, TimestampMixin):
    __tablename__ = "recordings"
    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id"))
    start_time = Column(DateTime, index=True)
    end_time = Column(DateTime)
    file_path = Column(String)
    size_bytes = Column(BigInteger)
    duration_sec = Column(Integer)
    
    camera = relationship("Camera", back_populates="recordings")

class Event(Base, SoftDeleteMixin, TimestampMixin):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id"))
    type = Column(String, index=True) # person, motion
    timestamp = Column(DateTime, default=func.now(), index=True)
    snapshot_path = Column(String, nullable=True)
    details = Column(JSON, nullable=True) # Confidence score, bounding box
    description = Column(String, nullable=True) # LLM generated description
    
    camera = relationship("Camera", back_populates="events")
    embedding = relationship("EventEmbedding", uselist=False, back_populates="event")
    zone_id = Column(Integer, ForeignKey("zones.id"), nullable=True)
    zone = relationship("Zone", back_populates="events")

class EventEmbedding(Base):
    __tablename__ = "event_embeddings"
    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id"), unique=True)
    embedding = Column(Vector(384)) # 384 dim for all-MiniLM-L6-v2
    
    event = relationship("Event", back_populates="embedding")

class Zone(Base, TimestampMixin):
    __tablename__ = "zones"
    id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.id"))
    name = Column(String)
    polygon = Column(JSON) # List of [x, y] normalized coordinates
    type = Column(String) # "intrusion", "loitering", "crossing"
    
    camera = relationship("Camera", back_populates="zones")
    events = relationship("Event", back_populates="zone")

Camera.zones = relationship("Zone", back_populates="camera")
