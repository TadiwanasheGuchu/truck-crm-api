# app/models/user.py
import enum

from sqlalchemy import Boolean, Column, Enum, ForeignKey, Integer, String

from app.core.database import Base


class UserRole(enum.Enum):
    admin = "admin"
    dispatcher = "dispatcher"
    driver = "driver"
    # portal account tied to a Client record; sees only that client's data
    client_user = "client_user"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    username = Column(String, nullable=False, unique=True)
    password_hash = Column(String, nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    email = Column(String, nullable=True)
