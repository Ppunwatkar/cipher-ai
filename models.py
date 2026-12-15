from sqlalchemy import Column, Integer, String, ForeignKey, Text, Float
from database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True)
    password = Column(String)
    name = Column(String)
    session_version = Column(Integer, default=0)

class Chat(Base):
    __tablename__ = "chats"
    id = Column(String, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    title = Column(String)
    pinned = Column(Integer, default=0)
    updated_at = Column(Float, default=0)

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True, index=True)
    chat_id = Column(String, ForeignKey("chats.id"))
    role = Column(String)
    content = Column(Text)
    meta = Column(Text)

class Document(Base):
    """Uploaded document text, kept in the database so the search index can be rebuilt after a restart."""
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True, index=True)
    owner = Column(String, index=True)
    filename = Column(String)
    content = Column(Text)
    created_at = Column(Float, default=0)
