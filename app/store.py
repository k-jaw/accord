import hashlib
import json
import math
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


def embedding(text, dimensions=384):
    """Offline signed feature hashing; lexical, NOT a semantic model."""
    vector = [0.0] * dimensions
    for token in re.findall(r'[a-z0-9]+', text.lower()):
        key = int.from_bytes(hashlib.sha256(token.encode()).digest()[:8], 'big')
        vector[key % dimensions] += 1 if key & (1 << 63) else -1
    length = math.sqrt(sum(v*v for v in vector)) or 1
    return [v/length for v in vector]


class Store:
    def __init__(self, directory):
        Path(directory).mkdir(parents=True, exist_ok=True)
        self.path = Path(directory) / 'acrcr.sqlite3'
        with self.connect() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY, name TEXT, kind TEXT, source TEXT, text TEXT,
                chunks TEXT, warnings TEXT, created_at TEXT, digest TEXT);
            CREATE TABLE IF NOT EXISTS reviews (id TEXT PRIMARY KEY, document_id TEXT, payload TEXT);
            CREATE TABLE IF NOT EXISTS vectors (
                id TEXT PRIMARY KEY, kind TEXT, text TEXT, metadata TEXT, vector TEXT, model TEXT);
            ''')

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def add_document(self, name, text, chunks, warnings, source='upload', kind='contract'):
        digest = hashlib.sha256(text.encode()).hexdigest()
        with self.connect() as db:
            row = db.execute('SELECT id FROM documents WHERE digest=? AND source=? AND kind=?',
                             (digest, source, kind)).fetchone()
            if row:
                return self.document(row[0])
            doc_id = uuid.uuid4().hex
            db.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?)',
                       (doc_id, name, kind, source, text, json.dumps([c.model_dump() for c in chunks]),
                        json.dumps(warnings), now(), digest))
        for chunk in chunks:
            self.put_vector(f'{doc_id}:{chunk.id}', kind, chunk.text,
                            {'document_id': doc_id, 'name': name, 'source': source, 'chunk_id': chunk.id},
                            embedding(chunk.text), 'local-hash-v1')
        return self.document(doc_id)

    def document(self, doc_id):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute('SELECT * FROM documents WHERE id=?', (doc_id,)).fetchone()
        if row is None:
            raise KeyError(doc_id)
        doc = dict(row)
        for field in ('chunks', 'warnings'):
            doc[field] = json.loads(doc[field])
        return doc

    def documents(self):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                'SELECT id,name,kind,source,created_at,length(text) AS characters FROM documents ORDER BY created_at DESC')]

    def put_vector(self, key, kind, text, metadata, vector, model):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?,?,?,?)',
                       (key, kind, text, json.dumps(metadata), json.dumps(vector), model))

    def search(self, query, kind='reference', limit=5, vector=None, model='local-hash-v1'):
        query_vector = embedding(query) if vector is None else vector
        norm = math.sqrt(sum(v*v for v in query_vector)) or 1
        with self.connect() as db:
            rows = db.execute('SELECT id,text,metadata,vector FROM vectors WHERE kind=? AND model=?',
                              (kind, model)).fetchall()
        hits = []
        for key, text, metadata, raw in rows:
            candidate = json.loads(raw)
            if len(candidate) != len(query_vector):
                continue
            cnorm = math.sqrt(sum(v*v for v in candidate)) or 1
            score = sum(a*b for a,b in zip(query_vector, candidate)) / (norm*cnorm)
            hits.append({'id': key, 'text': text, 'metadata': json.loads(metadata), 'score': round(score, 4)})
        return sorted(hits, key=lambda h: h['score'], reverse=True)[:limit]

    def save_review(self, review):
        with self.connect() as db:
            db.execute('INSERT INTO reviews VALUES (?,?,?)',
                       (review['id'], review['document_id'], json.dumps(review)))

    def review(self, review_id):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM reviews WHERE id=?', (review_id,)).fetchone()
        if row is None:
            raise KeyError(review_id)
        return json.loads(row[0])

    def reviews(self):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT payload FROM reviews ORDER BY rowid DESC')]
