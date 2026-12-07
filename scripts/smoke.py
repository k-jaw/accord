"""Verify an already-running local server; creates actual demo review records."""
import httpx

EXPECTED = {'sow-clean.md': [], 'sow-indemnification-cap.md': ['LEG-01'],
            'sow-payment-conflict.md': ['FIN-01'], 'sow-privacy-gap.md': ['SEC-01']}

with httpx.Client(base_url='http://127.0.0.1:8000', timeout=30) as client:
    response = client.get('/api/status')
    response.raise_for_status()
    assert response.json()['mode'] == 'demo', 'Run smoke checks in demo mode.'
    documents = client.get('/api/documents').json()
    print(f'Library: {len(documents)} documents')
    for name, expected in EXPECTED.items():
        doc = next(d for d in documents if d['name'] == name and d['source'].startswith('synthetic:'))
        response = client.post('/api/reviews', json={'document_id': doc['id']})
        response.raise_for_status()
        report = response.json()
        assert [f['policy_id'] for f in report['findings']] == expected
        assert not report['unresolved']
        assert client.get('/api/reviews/' + report['id'] + '/export').json() == report
        print(name, '→', report['disposition'], expected)
    hits = client.post('/api/search', json={'query':'governing law', 'kind':'reference'}).json()['hits']
    print(f'Reference search: {len(hits)} hits')
    for path in ('/', '/static/app.js', '/static/style.css', '/docs'):
        assert client.get(path).status_code == 200
    print('All HTTP smoke checks passed.')
