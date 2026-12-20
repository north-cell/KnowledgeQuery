"""Milvus adapter for the new, independently versioned collection."""
from threading import RLock
from .base import Hit

EMBEDDING_MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
DIMENSION = 384


class DenseIndex:
    def __init__(self, settings):
        self.settings = settings
        self.lock = RLock()
        self.client = None
        self.model = None
        self.collection = settings.RAG_COLLECTION
        if self.collection == getattr(settings, 'MILVUS_COLLECTION', None):
            raise ValueError('RAG collection must be independent of the legacy collection')

    def _ready(self):
        if self.model is None:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(EMBEDDING_MODEL, local_files_only=True)
            if self.model.get_sentence_embedding_dimension() != DIMENSION:
                self.model = None
                raise ValueError('Unexpected embedding dimension')
        self._connect()

    def _connect(self):
        if self.client is None:
            from pymilvus import MilvusClient
            uri = self.settings.RAG_MILVUS_URI or f'http://{self.settings.MILVUS_HOST}:{self.settings.MILVUS_PORT}'
            options = {'db_name': self.settings.MILVUS_DATABASE or 'default'} if uri.startswith('http') else {}
            client = MilvusClient(uri=uri, timeout=10, **options)
            if not client.has_collection(self.collection):
                client.create_collection(self.collection, dimension=DIMENSION,
                                         id_type='string', max_length=64, metric_type='COSINE')
            fields = client.describe_collection(self.collection)['fields']
            vector = next(field for field in fields if field['name'] == 'vector')
            index = client.describe_index(self.collection, client.list_indexes(self.collection)[0])
            if int(vector['params']['dim']) != DIMENSION or index['metric_type'] != 'COSINE':
                client.close()
                raise ValueError('Incompatible Milvus collection')
            client.load_collection(self.collection)
            self.client = client

    def upsert(self, passages):
        if not passages:
            return
        with self.lock:
            self._ready()
            for start in range(0, len(passages), 64):
                batch = passages[start:start + 64]
                vectors = self.model.encode([p.title + '\n' + p.text for p in batch], normalize_embeddings=True)
                self.client.upsert(self.collection, data=[dict(id=p.id, vector=v.tolist()) for p, v in zip(batch, vectors)])
            self.client.flush(self.collection)
            for start in range(0, len(passages), 100):
                ids = [p.id for p in passages[start:start + 100]]
                if len(self.client.get(self.collection, ids=ids, output_fields=['id'])) != len(ids):
                    raise ValueError('Incomplete vector index')

    def search(self, query, ids, k):
        if not ids:
            return []
        with self.lock:
            self._ready()
            vector = self.model.encode([query], normalize_embeddings=True)[0].tolist()
            # Search only authorized active chunk IDs, before ranking.
            import json
            rows = []
            for start in range(0, len(ids), 500):
                batch = ids[start:start + 500]
                rows.extend(self.client.search(self.collection, data=[vector],
                            filter='id in ' + json.dumps(batch), limit=k,
                            search_params={'metric_type': 'COSINE', 'params': {}},
                            consistency_level='Strong')[0])
            rows.sort(key=lambda row: -row['distance'])
            return [Hit(row['id'], i, row['distance'], 'COSINE', 'dense')
                    for i, row in enumerate(rows[:k], 1)]

    def delete(self, ids):
        if not ids:
            return
        with self.lock:
            self._connect()
            for start in range(0, len(ids), 500):
                self.client.delete(self.collection, ids=ids[start:start + 500])


class Reranker:
    def __init__(self, name):
        self.name = name
        self.model = None
        self.lock = RLock()

    def __call__(self, query, passages):
        with self.lock:
            if self.model is None:
                from sentence_transformers import CrossEncoder
                self.model = CrossEncoder(self.name, local_files_only=True)
            return self.model.predict([(query, p.title + '\n' + p.text) for p in passages]).tolist()
