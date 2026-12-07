import base64
import binascii
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlparse
from typing import Literal
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, Response, JSONResponse
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from app.models import ReviewRequest, ObjectRequest, SearchRequest
from app.parser import extract, MAX_BYTES
from app.review import POLICY, run_review
from app.store import Store, embedding

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
store = Store(os.getenv('ACRCR_DATA_DIR', str(ROOT / '.runtime')))
mode = os.getenv('REVIEW_MODE', 'demo')
if mode not in ('demo', 'oci'):
    raise ValueError('REVIEW_MODE must be demo or oci.')
access_token = os.getenv('WORKBENCH_ACCESS_TOKEN', '')
if (mode == 'oci' or os.getenv('WORKBENCH_REQUIRE_AUTH') == '1') and len(access_token) < 24:
    raise ValueError('Set WORKBENCH_ACCESS_TOKEN to at least 24 characters for the protected workbench.')
review_slots = BoundedSemaphore(1)
provider, oracle = None, None
if mode == 'oci':
    from app.oci_backend import OCIBackend, OracleVectors
    provider = OCIBackend()
    if os.getenv('ORACLE_DSN'):
        oracle = OracleVectors()


def index_document(doc):
    if provider and provider.model:
        vectors = provider.embed([c['text'] for c in doc['chunks']])
        for chunk, vector in zip(doc['chunks'], vectors):
            key = f"{doc['id']}:{chunk['id']}"
            metadata = {'document_id': doc['id'], 'name': doc['name'],
                        'source': doc['source'], 'chunk_id': chunk['id']}
            if oracle:
                oracle.put(key, doc['kind'], chunk['text'], metadata, vector, provider.model)
            else:
                store.put_vector(key, doc['kind'], chunk['text'], metadata, vector, provider.model)


def ingest(name, content, source='upload', kind='contract'):
    text, chunks, warnings = extract(name, content)
    doc = store.add_document(Path(name).name, text, chunks, warnings, source, kind)
    index_document(doc)
    return doc


@asynccontextmanager
async def lifespan(app):
    # Seed the five paired files; source metadata distinguishes these from real contracts.
    for path in sorted((ROOT/'data/synthetic').glob('*.md')):
        kind = 'policy' if path.name.startswith('corporate') else 'contract'
        text, chunks, warnings = extract(path.name, path.read_bytes())
        store.add_document(path.name, text, chunks, warnings, 'synthetic:'+path.stem, kind)
    for rule in POLICY['rules']:
        store.put_vector('policy:'+rule['id'], 'policy', rule['text'],
                         {'policy_id': rule['id'], 'version': POLICY['version']},
                         embedding(rule['text']), 'local-hash-v1')
    # OCI indexing is explicit (POST /api/index), avoiding hidden startup cloud calls.
    yield

app = FastAPI(title='Accord · Contract Review', version='0.2.0', lifespan=lifespan)
@app.middleware('http')
async def protect_workspace(request, call_next):
    if request.url.path == '/healthz':
        return JSONResponse({'status': 'ok'})
    if access_token:
        try:
            scheme, encoded = request.headers.get('authorization', '').split(' ', 1)
            user, password = base64.b64decode(encoded, validate=True).decode('utf-8').split(':', 1)
            valid = (scheme.lower() == 'basic' and hmac.compare_digest(user.encode(), b'accord')
                     and hmac.compare_digest(password.encode(), access_token.encode()))
        except (ValueError, UnicodeError, binascii.Error):
            valid = False
        if not valid:
            return JSONResponse({'detail': 'Workspace authentication required.'}, status_code=401,
                                headers={'WWW-Authenticate': 'Basic realm="Accord", charset="UTF-8"'})
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        origin = request.headers.get('origin')
        if origin and urlparse(origin).netloc != request.headers.get('host'):
            return JSONResponse({'detail': 'Cross-origin changes are not allowed.'}, status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    response.headers['Cache-Control'] = 'no-store'
    return response


app.mount('/static', StaticFiles(directory=ROOT/'app/static'), name='static')

@app.get('/')
def home():
    return FileResponse(ROOT/'app/static/index.html')

@app.get('/api/status')
def status():
    return {'mode': mode, 'policy_version': POLICY['version'],
            'retrieval': 'Oracle AI Vector Search' if oracle else ('OCI embeddings · local cosine' if provider and provider.model else 'Local lexical hashing'),
            'semantic_indexing_configured': bool(provider and provider.model),
            'storage': 'SQLite local metadata', 'object_storage_configured': bool(os.getenv('OCI_NAMESPACE') and os.getenv('OCI_BUCKET')),
            'human_signoff_required': True}

@app.get('/api/policy')
def policy():
    return POLICY

@app.get('/api/documents')
def documents():
    return store.documents()

@app.get('/api/documents/{doc_id}')
def document(doc_id: str):
    try:
        return store.document(doc_id)
    except KeyError:
        raise HTTPException(404, 'Document not found.')

@app.post('/api/documents', status_code=201)
async def upload(file: UploadFile = File(...), kind: Literal['contract', 'evidence'] = Form('contract')):
    content = await file.read(MAX_BYTES + 1)
    try:
        return await run_in_threadpool(ingest, file.filename or 'upload', content, 'upload', kind)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception:
        raise HTTPException(422, 'Document extraction or indexing failed. Check the file and server configuration.')
    finally:
        await file.close()

@app.post('/api/objects', status_code=201)
def object_ingest(body: ObjectRequest):
    if not provider:
        raise HTTPException(409, 'Object Storage ingestion requires REVIEW_MODE=oci and OCI configuration.')
    try:
        source = f"oci://{os.environ.get('OCI_BUCKET', '')}/{body.object_name}"
        return ingest(body.object_name, provider.get_object(body.object_name), source)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except Exception:
        raise HTTPException(502, 'OCI object fetch or indexing failed. Check credentials, IAM and object name.')

@app.post('/api/index')
def index():
    if not provider or not provider.model:
        raise HTTPException(409, 'Set OCI_EMBED_MODEL_ID in OCI mode to enable semantic indexing.')
    try:
        for doc in store.documents():
            index_document(store.document(doc['id']))
        vectors = provider.embed([r['text'] for r in POLICY['rules']])
        for rule, vector in zip(POLICY['rules'], vectors):
            meta = {'policy_id': rule['id'], 'version': POLICY['version']}
            if oracle:
                oracle.put('policy:'+rule['id'], 'policy', rule['text'], meta, vector, provider.model)
            else:
                store.put_vector('policy:'+rule['id'], 'policy', rule['text'], meta, vector, provider.model)
        return {'status': 'indexed', 'documents': len(store.documents())}
    except Exception:
        raise HTTPException(502, 'OCI embedding or vector indexing failed. Check configuration and schema.')

@app.post('/api/search')
def search(body: SearchRequest):
    try:
        hits = retrieve(body.query, body.kind)
        return {'hits': hits, 'method': status()['retrieval'], 'kind': body.kind}
    except Exception:
        raise HTTPException(502, 'Vector retrieval failed. Check indexing and provider configuration.')


def retrieve(query, kind, limit=5):
    if provider and provider.model:
        vector = provider.embed([query], query=True)[0]
        return oracle.search(vector, kind, provider.model, limit) if oracle else store.search(
            query, kind, limit=limit, vector=vector, model=provider.model)
    return store.search(query, kind, limit=limit)

@app.get('/api/reviews')
def reviews():
    return store.reviews()

@app.post('/api/reviews', status_code=201)
def review(body: ReviewRequest):
    try:
        doc = store.document(body.document_id)
    except KeyError:
        raise HTTPException(404, 'Document not found.')
    if doc['kind'] != 'contract':
        raise HTTPException(422, 'Select a contract rather than a policy or reference document.')
    doc['supporting_documents'] = []
    for supporting_id in body.supporting_document_ids:
        if supporting_id == doc['id']:
            raise HTTPException(422, 'The contract cannot be its own supporting document.')
        try:
            support = store.document(supporting_id)
        except KeyError:
            raise HTTPException(404, 'Supporting document not found.')
        if support['kind'] == 'policy':
            raise HTTPException(422, 'Supporting documents cannot replace the corporate policy.')
        doc['supporting_documents'].append(support)
    if sum(len(s['text']) for s in doc['supporting_documents']) > 30000:
        raise HTTPException(422, 'Supporting evidence exceeds 30,000 characters. Select shorter documents.')
    # Retrieval is supplied to specialists only as non-normative reference context.
    retrieval_warning = None
    try:
        doc['reference_examples'] = retrieve(doc['text'][:1800], 'reference', limit=3)
    except Exception:
        doc['reference_examples'] = []
        retrieval_warning = 'Supporting reference retrieval failed; no reference context was available.'
        doc['warnings'].append(retrieval_warning)
    if not review_slots.acquire(blocking=False):
        raise HTTPException(429, 'A review is already running. Wait for it to complete.')
    try:
        report = run_review(doc, provider)
    finally:
        review_slots.release()
    report['supporting_documents'] = [
        {'id': s['id'], 'name': s['name'], 'digest': s['digest']}
        for s in doc['supporting_documents']]
    report['reference_examples'] = doc['reference_examples']
    report['reference_method'] = status()['retrieval']
    store.save_review(report)
    return report

@app.get('/api/reviews/{review_id}')
def get_review(review_id: str):
    try:
        return store.review(review_id)
    except KeyError:
        raise HTTPException(404, 'Review not found.')

@app.get('/api/reviews/{review_id}/export')
def export_review(review_id: str):
    report = get_review(review_id)
    return Response(json.dumps(report, indent=2), media_type='application/json',
                    headers={'Content-Disposition': f'attachment; filename="review-{review_id[:8]}.json"'})
