from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, ForeignKey, Boolean
from . import Base


class KnowledgeBase(Base):
    __tablename__ = 'knowledge_bases'
    id = Column(String(32), primary_key=True)
    owner_id = Column(Integer, index=True)
    name = Column(String(100), nullable=False)
    visibility = Column(String(16), nullable=False)
    active_revision = Column(Integer, nullable=False, default=0)


class KnowledgeDocument(Base):
    __tablename__ = 'documents'
    id = Column(String(32), primary_key=True)
    kb_id = Column(String(32), ForeignKey('knowledge_bases.id', ondelete='CASCADE'), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    checksum = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False)
    error = Column(String(64))
    size_bytes = Column(Integer, nullable=False)
    dense_ready = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False)


class Chunk(Base):
    __tablename__ = 'chunks'
    id = Column(String(64), primary_key=True)
    doc_id = Column(String(32), ForeignKey('documents.id', ondelete='CASCADE'), nullable=False, index=True)
    ordinal = Column(Integer, nullable=False)
    revision = Column(String(64), nullable=False)
    section_id = Column(String(64), nullable=False)
    text = Column(Text, nullable=False)
    details = Column(JSON, nullable=False)


class RunKnowledge(Base):
    __tablename__ = 'run_knowledge'
    run_id = Column(String(32), ForeignKey('agent_runs.id', ondelete='CASCADE'), primary_key=True)
    kb_id = Column(String(32), ForeignKey('knowledge_bases.id', ondelete='CASCADE'), primary_key=True)
