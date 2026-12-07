import importlib
from fastapi.testclient import TestClient
import pytest

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ACRCR_DATA_DIR',str(tmp_path/'api'))
    monkeypatch.setenv('REVIEW_MODE','demo')
    import app.main
    module = importlib.reload(app.main)
    with TestClient(module.app) as client:
        yield client


def test_full_review_and_export(client):
    assert client.get('/').status_code == 200
    response=client.post('/api/documents',files={'file':('vendor.txt',b'Invoices payable Net 15.','text/plain')})
    assert response.status_code==201
    doc=response.json()
    report=client.post('/api/reviews',json={'document_id':doc['id']}).json()
    assert report['findings'][0]['policy_id']=='FIN-01'
    assert report['unresolved']
    exported=client.get(f"/api/reviews/{report['id']}/export")
    assert exported.json()==report
    assert 'attachment' in exported.headers['content-disposition']
    assert client.get('/api/documents/nonexistent').status_code==404
    assert client.post('/api/objects',json={'object_name':'sow.pdf'}).status_code==409


def test_policy_cannot_be_reviewed_and_bad_file_rejected(client):
    docs=client.get('/api/documents').json()
    policy=next(d for d in docs if d['kind']=='policy')
    assert client.post('/api/reviews',json={'document_id':policy['id']}).status_code==422
    assert client.post('/api/documents',files={'file':('bad.exe',b'not a document')}).status_code==422
    assert client.post('/api/documents',files={'file':('empty.txt',b' ')}).status_code==422
