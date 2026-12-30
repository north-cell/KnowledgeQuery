from datetime import datetime, timezone
from sqlalchemy import Text, Column, Integer, String, DateTime, JSON, ForeignKey, UniqueConstraint
from . import Base


class Run(Base):
    __tablename__ = 'agent_runs'
    __table_args__ = (UniqueConstraint('session_id', 'client_request_id'),)
    id = Column(String(32), primary_key=True)
    session_id = Column(Integer, ForeignKey('chat_sessions.id', ondelete='CASCADE'), nullable=False)
    user_message_id = Column(Integer, ForeignKey('chat_messages.id', ondelete='CASCADE'), nullable=False)
    assistant_message_id = Column(Integer, ForeignKey('chat_messages.id', ondelete='CASCADE'))
    client_request_id = Column(String(128, collation='utf8mb4_bin'), nullable=False)
    request_hash = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, index=True)
    model = Column(String(200), nullable=False)
    error_code = Column(String(64))
    started_at = Column(DateTime, nullable=False)
    ended_at = Column(DateTime)
    usage_json = Column(JSON, nullable=False, default=dict)
    answer_json = Column(JSON)
    last_seq = Column(Integer, nullable=False, default=0)


class RunGraph(Base):
    __tablename__ = 'run_graphs'
    run_id = Column(String(32), ForeignKey('agent_runs.id', ondelete='CASCADE'), primary_key=True)
    cypher = Column(Text, nullable=False)
    result_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class Evidence(Base):
    __tablename__ = 'run_evidence'
    run_id = Column(String(32), ForeignKey('agent_runs.id', ondelete='CASCADE'), primary_key=True)
    ref = Column(String(12), primary_key=True)
    source_id = Column(String(256), nullable=False)
    revision = Column(String(128), nullable=False)
    source_type = Column(String(32), nullable=False)
    locator = Column(JSON, nullable=False)
    title = Column(String(512), nullable=False)
    excerpt = Column(String(1500), nullable=False)
    urls_json = Column(JSON, nullable=False)
    checked_at = Column(String(64))

    def public(self):
        return dict(ref=self.ref, source_id=self.source_id, revision=self.revision,
                    source_type=self.source_type, locator=self.locator, title=self.title,
                    excerpt=self.excerpt, urls=self.urls_json, checked_at=self.checked_at)


class Event(Base):
    __tablename__ = 'run_events'
    run_id = Column(String(32), ForeignKey('agent_runs.id', ondelete='CASCADE'), primary_key=True)
    seq = Column(Integer, primary_key=True)
    type = Column(String(32), nullable=False)
    payload_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, index=True)


class Document(Base):
    __tablename__ = 'agent_documents'
    id = Column(String(32), primary_key=True)
    session_id = Column(Integer, ForeignKey('chat_sessions.id', ondelete='CASCADE'), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    revision = Column(String(64), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    chunks_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False)

    def public(self):
        return dict(id=self.id, filename=self.filename, size_bytes=self.size_bytes,
                    chunk_count=len(self.chunks_json),
                    created_at=self.created_at.isoformat() + 'Z')
