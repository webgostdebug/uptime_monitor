from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, ForeignKey, Float
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

# 1. Database Setup (SQLite for MVP)
SQLALCHEMY_DATABASE_URL = "sqlite:///./uptime.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# 2. Schema Definitions

class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True)
    password_hash = Column(String)
    
    # A user can have multiple monitors
    monitors = relationship("Monitor", back_populates="owner")

class Monitor(Base):
    __tablename__ = "monitors"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    url = Column(String, index=True)
    interval_minutes = Column(Integer, default=5)
    
    # Status tracking
    is_up = Column(Boolean, default=True)
    last_checked_at = Column(DateTime, nullable=True)
    
    owner = relationship("User", back_populates="monitors")
    pings = relationship("Ping", back_populates="monitor")

class Ping(Base):
    __tablename__ = "pings"
    
    id = Column(Integer, primary_key=True, index=True)
    monitor_id = Column(Integer, ForeignKey("monitors.id"))
    checked_at = Column(DateTime, default=datetime.utcnow)
    status_code = Column(Integer)
    response_time_ms = Column(Float)
    
    monitor = relationship("Monitor", back_populates="pings")

# 3. Create the tables in the database
Base.metadata.create_all(bind=engine)