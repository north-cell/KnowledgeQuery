from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4
import logging

from config.config_info import settings
from core.databases import SessionLocal, User
from core.databases.agent import Evidence, Event, Run
from core.databases.knowledge import KnowledgeBase, KnowledgeDocument, Chunk, RunKnowledge
from core.rag.base import Passage, passage_id, retrieve
from core.rag.dense import DenseIndex, Reranker

PUBLIC_ID = 'public'
MAX_BYTES = 2 * 1024 * 1024
MAX_DOCUMENTS = 20
logger = logging.getLogger(__name__)


class KnowledgeError(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code
        super().__init__(code)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def redact(db, source_id, kb_id=None):
    rows = db.query(Evidence).filter_by(source_id=source_id).all()
    run_ids = {row.run_id for row in rows}
    for row in rows:
        row.title = '原文已移除'
        row.excerpt = '原文已移除'
        row.locator = ''
        row.urls_json = []
        row.checked_at = None
    related = Event.run_id.in_(run_ids)
    if kb_id is not None:
        # Retrieval may have streamed before a failed run could save its answer.
        related |= Event.run_id.in_(db.query(RunKnowledge.run_id).filter_by(kb_id=kb_id))
    for event in db.query(Event).filter(related, Event.type == 'evidence.ready'):
        payload = event.payload_json.copy()
        if not any(item['source_id'] == source_id for item in payload['evidence']):
            continue
        payload['evidence'] = [
            dict(item, title='原文已移除', excerpt='原文已移除', locator='', urls=[], checked_at=None)
            if item['source_id'] == source_id else item for item in payload['evidence']]
        event.payload_json = payload
    if kb_id is not None:
        events = db.query(Event).join(RunKnowledge, RunKnowledge.run_id == Event.run_id).filter(
            RunKnowledge.kb_id == kb_id, Event.type == 'tool.finished')
        for event in events:
            payload = event.payload_json.copy()
            documents = payload.get('documents', [])
            if any(item.get('source_id') == source_id for item in documents):
                payload['documents'] = [
                    dict(item, title='原文已移除', text='原文已移除', locator='', urls=[])
                    if item.get('source_id') == source_id else item for item in documents]
                event.payload_json = payload


class KnowledgeService:
    def __init__(self, factory, mode=None, dense=None, rerank=None, build_dense=None):
        self.db = factory
        self.mode = mode or settings.RETRIEVER_MODE
        self.dense = dense if dense is not None else DenseIndex(settings)
        self.build_dense = settings.RAG_BUILD_DENSE if build_dense is None else build_dense
        self.rerank = rerank
        if rerank is None and settings.RAG_RERANK_MODEL:
            self.rerank = Reranker(settings.RAG_RERANK_MODEL)

    def access(self, db, uid, kid, write=False, admin=False, lock=False):
        query = db.query(KnowledgeBase).filter_by(id=kid)
        kb = (query.with_for_update() if lock else query).first()
        if not kb or kb.visibility == 'deleted' or (kb.visibility != 'public' and kb.owner_id != uid):
            raise KnowledgeError(404, 'knowledge_not_found')
        if write and kb.visibility == 'public':
            user = db.get(User, uid) if not admin else None
            if not admin and (not user or user.role_type != 1):
                raise KnowledgeError(403, 'knowledge_read_only')
        return kb

    def list(self, uid):
        with self.db() as db:
            user = db.get(User, uid)
            bases = db.query(KnowledgeBase).filter(
                (KnowledgeBase.visibility == 'public') |
                ((KnowledgeBase.visibility == 'private') & (KnowledgeBase.owner_id == uid)))
            return [dict(id=kb.id, name=kb.name, visibility=kb.visibility,
                         active_revision=kb.active_revision,
                         writable=kb.owner_id == uid or bool(user and user.role_type == 1 and kb.visibility == 'public'))
                    for kb in bases.order_by(KnowledgeBase.visibility.desc(), KnowledgeBase.name)]

    def create(self, uid, name):
        with self.db.begin() as db:
            kb = KnowledgeBase(id=uuid4().hex, owner_id=uid, name=name, visibility='private', active_revision=0)
            db.add(kb)
            return dict(id=kb.id, name=name, visibility='private', writable=True, active_revision=0)

    def _public_document(self, db, doc):
        return dict(id=doc.id, filename=doc.filename, size_bytes=doc.size_bytes,
                    checksum=doc.checksum, status=doc.status, error=doc.error,
                    dense_ready=doc.dense_ready, chunk_count=db.query(Chunk).filter_by(doc_id=doc.id).count(),
                    created_at=doc.created_at.isoformat() + 'Z')

    def documents(self, uid, kid):
        with self.db() as db:
            self.access(db, uid, kid)
            return [self._public_document(db, doc) for doc in db.query(KnowledgeDocument)
                    .filter(KnowledgeDocument.kb_id == kid, KnowledgeDocument.status != 'deleted')
                    .order_by(KnowledgeDocument.created_at.desc())]

    def preview(self, uid, kid, did):
        with self.db() as db:
            self.access(db, uid, kid)
            doc = db.query(KnowledgeDocument).filter_by(id=did, kb_id=kid, status='ready').first()
            if not doc:
                raise KnowledgeError(404, 'document_not_found')
            return [dict(id=c.id, text=c.text, **c.details) for c in db.query(Chunk)
                    .filter_by(doc_id=did).order_by(Chunk.ordinal)]

    def _passage(self, doc, chunk):
        details = chunk.details
        return Passage(chunk.id, doc.id, chunk.revision, details['title'], chunk.text,
                       details['locator'], tuple(details.get('urls', [])), details.get('checked_at'),
                       'public_knowledge' if doc.kb_id == PUBLIC_ID else 'knowledge')

    def snapshot(self, db, uid, kid, consent=False, lock=False):
        kb = self.access(db, uid, kid, lock=lock)
        if kb.visibility == 'private' and not consent:
            raise KnowledgeError(403, 'model_consent_required')
        rows = db.query(KnowledgeDocument, Chunk).join(Chunk, Chunk.doc_id == KnowledgeDocument.id).filter(
            KnowledgeDocument.kb_id == kid, KnowledgeDocument.status == 'ready'
        ).order_by(KnowledgeDocument.created_at, Chunk.ordinal).all()
        if self.mode != 'lexical':
            if any(not doc.dense_ready for doc, _ in rows) or not self.dense.has_ids([chunk.id for _, chunk in rows]):
                raise KnowledgeError(409, 'index_not_ready')
        return tuple(self._passage(doc, chunk) for doc, chunk in rows)

    def search(self, query, passages, k=3, queries=None):
        return retrieve(query, passages, k, self.mode, self.dense, self.rerank, queries,
                        expand=bool(passages) and all(p.source_type == 'public_knowledge' for p in passages),
                        candidate_k=settings.RAG_CANDIDATE_K, rerank_k=settings.RAG_RERANK_K)

    def _idle(self, db, kid):
        if db.query(Run.id).join(RunKnowledge, RunKnowledge.run_id == Run.id).filter(
                RunKnowledge.kb_id == kid, Run.status.in_(('queued', 'running'))).first():
            raise KnowledgeError(409, 'knowledge_in_use')

    def _retire(self, db, doc):
        doc.status = 'deleted'
        redact(db, doc.id, doc.kb_id)
        # Retain IDs for vector cleanup, but remove private text immediately.
        for chunk in db.query(Chunk).filter_by(doc_id=doc.id):
            chunk.text = ''
            chunk.details = {}

    def cleanup(self, did):
        # The tombstone prevents any new retrieval even if Milvus cleanup fails.
        with self.db() as db:
            doc = db.get(KnowledgeDocument, did)
            if not doc or (doc.status != 'deleted' and not (doc.status == 'failed' and doc.dense_ready)):
                return
            ids = [c.id for c in db.query(Chunk).filter_by(doc_id=did)]
            indexed = doc.dense_ready or doc.error == 'vector_cleanup'
        if indexed:
            try:
                self.dense.delete(ids)
            except Exception:
                logger.warning('Vector cleanup deferred for document %s', did)
                return
        with self.db.begin() as db:
            doc = db.get(KnowledgeDocument, did)
            if doc and doc.status == 'deleted':
                db.query(Chunk).filter_by(doc_id=did).delete()
                db.delete(doc)
            elif doc and doc.status == 'failed':
                doc.dense_ready = False

    def cleanup_pending(self):
        with self.db() as db:
            ids = [doc.id for doc in db.query(KnowledgeDocument).filter(
                (KnowledgeDocument.status == 'deleted') |
                ((KnowledgeDocument.status == 'failed') & KnowledgeDocument.dense_ready))]
            deleted_bases = [kb.id for kb in db.query(KnowledgeBase).filter_by(visibility='deleted')]
        for did in ids:
            self.cleanup(did)
        for kid in deleted_bases:
            self.cleanup_base(kid)

    def cleanup_base(self, kid):
        with self.db.begin() as db:
            kb = db.query(KnowledgeBase).filter_by(id=kid, visibility='deleted').with_for_update().first()
            if kb and not db.query(KnowledgeDocument.id).filter_by(kb_id=kid).first():
                db.delete(kb)

    def recover(self):
        with self.db.begin() as db:
            for doc in db.query(KnowledgeDocument).filter_by(status='indexing'):
                doc.status = 'failed'
                doc.dense_ready = doc.error == 'vector_cleanup'
                doc.error = 'index_interrupted'
        self.cleanup_pending()

    def ingest(self, uid, kid, source, size, admin=False, replace_filenames=()):
        if not source.chunks:
            raise KnowledgeError(422, 'no_extractable_text')
        did = source.id
        indexed = self.mode != 'lexical' or self.build_dense
        if replace_filenames and (not admin or kid != PUBLIC_ID):
            raise KnowledgeError(403, 'knowledge_read_only')
        with self.db.begin() as db:
            self.access(db, uid, kid, write=True, admin=admin, lock=True)
            documents = db.query(KnowledgeDocument).filter_by(kb_id=kid)
            existing = documents.filter_by(checksum=source.revision, status='ready').first()
            filename = existing.filename if existing else source.filename
            replacement_names = (filename, *replace_filenames)
            other_ready = replace_filenames and documents.filter(
                KnowledgeDocument.filename.in_(replace_filenames), KnowledgeDocument.status == 'ready').first()
            if existing and not other_ready:
                ids = [chunk.id for chunk in db.query(Chunk).filter_by(doc_id=existing.id)]
                if not indexed or (existing.dense_ready and self.dense.has_ids(ids)):
                    return self._public_document(db, existing)
            if documents.filter_by(status='indexing').first():
                raise KnowledgeError(409, 'indexing_active')
            old = documents.filter(KnowledgeDocument.filename.in_(replacement_names),
                                   KnowledgeDocument.status == 'ready').first()
            if not old and documents.filter_by(status='ready').count() >= MAX_DOCUMENTS:
                raise KnowledgeError(409, 'document_limit')
            doc = KnowledgeDocument(id=did, kb_id=kid, filename=filename, checksum=source.revision,
                                    status='indexing', size_bytes=size, dense_ready=False, created_at=now())
            db.add(doc)
            db.flush()
            passages = []
            for i, item in enumerate(source.chunks):
                details = {key: value for key, value in item.items() if key not in ('text', 'revision', 'section_id')}
                details.setdefault('title', filename)
                chunk = Chunk(id=passage_id(did, i), doc_id=did, ordinal=i,
                              revision=item.get('revision', source.revision),
                              section_id=item.get('section_id', sha256(f'{source.filename}:{i}'.encode()).hexdigest()),
                              text=item['text'], details=details)
                db.add(chunk)
                passages.append(self._passage(doc, chunk))
            if indexed:
                doc.error = 'vector_cleanup'
        retired = []
        try:
            if indexed:
                self.dense.upsert(passages)
            with self.db.begin() as db:
                kb = self.access(db, uid, kid, write=True, admin=admin, lock=True)
                doc = db.get(KnowledgeDocument, did)
                old_docs = db.query(KnowledgeDocument).filter(
                    KnowledgeDocument.kb_id == kid, KnowledgeDocument.filename.in_(replacement_names),
                    KnowledgeDocument.id != did, KnowledgeDocument.status == 'ready').all()
                if old_docs:
                    self._idle(db, kid)
                for old in old_docs:
                    self._retire(db, old)
                    retired.append(old.id)
                doc.status = 'ready'
                doc.error = None
                doc.dense_ready = indexed
                kb.active_revision += 1
                result = self._public_document(db, doc)
        except Exception as exc:
            logger.warning('Knowledge indexing failed (%s)', type(exc).__name__)
            if indexed:
                try:
                    self.dense.delete([p.id for p in passages])
                    indexed = False
                except Exception:
                    pass
            with self.db.begin() as db:
                doc = db.get(KnowledgeDocument, did)
                doc.status = 'failed'
                doc.dense_ready = indexed  # cleanup may still be required
                doc.error = exc.code if isinstance(exc, KnowledgeError) else 'index_failed'
                return self._public_document(db, doc)
        for old_id in retired:
            self.cleanup(old_id)
        return result

    def rebuild_dense(self):
        """Populate the configured collection for every ready knowledge document."""
        with self.db() as db:
            knowledge_ids = [(kb.id, kb.owner_id or 0) for kb in db.query(KnowledgeBase)
                             .filter(KnowledgeBase.visibility != 'deleted')]
        rebuilt = 0
        for kid, owner in knowledge_ids:
            with self.db.begin() as db:
                self.access(db, owner, kid, write=True, admin=True, lock=True)
                self._idle(db, kid)
                documents = db.query(KnowledgeDocument).filter_by(kb_id=kid)
                if documents.filter_by(status='indexing').first():
                    raise KnowledgeError(409, 'indexing_active')
                for doc in documents.filter_by(status='ready'):
                    chunks = db.query(Chunk).filter_by(doc_id=doc.id).order_by(Chunk.ordinal).all()
                    passages = [self._passage(doc, chunk) for chunk in chunks]
                    if not doc.dense_ready or not self.dense.has_ids([p.id for p in passages]):
                        self.dense.upsert(passages)
                        doc.dense_ready = True
                        rebuilt += len(passages)
        return rebuilt

    def delete(self, uid, kid, did):
        with self.db.begin() as db:
            kb = self.access(db, uid, kid, write=True, lock=True)
            doc = db.query(KnowledgeDocument).filter_by(id=did, kb_id=kid).first()
            if not doc or doc.status == 'deleted':
                raise KnowledgeError(404, 'document_not_found')
            if doc.status == 'indexing':
                raise KnowledgeError(409, 'indexing_active')
            if doc.status == 'ready':
                self._idle(db, kid)
                kb.active_revision += 1
            self._retire(db, doc)
        self.cleanup(did)

    def delete_base(self, uid, kid):
        with self.db.begin() as db:
            kb = self.access(db, uid, kid, write=True, lock=True)
            if kb.visibility == 'public':
                raise KnowledgeError(403, 'knowledge_read_only')
            documents = db.query(KnowledgeDocument).filter_by(kb_id=kid).all()
            if any(doc.status == 'indexing' for doc in documents):
                raise KnowledgeError(409, 'indexing_active')
            self._idle(db, kid)
            # Preserve the cleanup IDs until all corresponding vectors are removed.
            kb.visibility = 'deleted'
            for doc in documents:
                if doc.status != 'deleted':
                    self._retire(db, doc)
            ids = [doc.id for doc in documents]
        for did in ids:
            self.cleanup(did)
        self.cleanup_base(kid)


knowledge = KnowledgeService(SessionLocal)
