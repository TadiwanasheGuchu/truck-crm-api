# app/models/user.py
import enum

from sqlalchemy import Column, Enum, ForeignKey, Integer, String

from app.core.database import Base


class UserRole(enum.Enum):
    admin = "admin"
    dispatcher = "dispatcher"
    driver = "driver"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    username = Column(String, nullable=False, unique=True)
    password_hash = Column(String, nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    driver_id = Column(Integer, nullable=True)
