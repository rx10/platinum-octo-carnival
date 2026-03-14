from sqlalchemy import Column, String, Text, DateTime, Float
from sqlalchemy.sql import func
from app.database import Base
import uuid


class Job(Base):
    __tablename__ = "jobs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    indeed_id = Column(String, unique=True, index=True, nullable=False)
    title = Column(String, nullable=False)
    company = Column(String, nullable=False)
    location = Column(String, nullable=True)
    salary = Column(String, nullable=True)
    job_type = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    url = Column(String, nullable=True)
    date_posted = Column(String, nullable=True)
    scraped_at = Column(DateTime(timezone=True), server_default=func.now())
    search_query = Column(String, nullable=True)
    search_location = Column(String, nullable=True)
