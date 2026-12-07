import json
import pytest
from scripts.import_public import import_cuad, import_sec
from app.store import Store


def test_cuad_ingests_ground_truth_as_reference_not_policy(tmp_path, monkeypatch):
    monkeypatch.setattr('scripts.import_public.ROOT', tmp_path)
    context = 'This agreement is governed by Delaware law.'
    data = {'data':[{'title':'Example','paragraphs':[{'context':context,'qas':[
        {'id':'example__Governing Law','question':'Highlight governing law.','is_impossible':False,
         'answers':[{'text':'Delaware law','answer_start':30}]}]}]}]}
    path=tmp_path/'cuad.json'
    path.write_text(json.dumps(data))
    store=Store(tmp_path/'db')
    assert import_cuad(path,store,1)==1
    assert {d['kind'] for d in store.documents()} == {'contract','reference'}
    assert not store.search('Delaware','policy')
    assert store.search('Delaware','reference')
    manifest=json.loads((tmp_path/'data/public/cuad-manifest.json').read_text())
    assert manifest['annotations'][0]['answers'][0]['answer_start']==30
    assert 'CC BY 4.0' in manifest['attribution']


@pytest.mark.parametrize('url', ['http://www.sec.gov/Archives/edgar/data/1/2/ex.htm',
    'https://example.com/Archives/edgar/data/1/2/ex.htm',
    'https://www.sec.gov.evil.com/Archives/edgar/data/1/2/ex.htm',
    'https://www.sec.gov/Archives/edgar/data/1/2/../secret.htm',
    'https://www.sec.gov/Archives/edgar/data/1/2/ex.htm?redirect=foo'])
def test_sec_import_rejects_nonexhibit_urls(tmp_path,url):
    with pytest.raises(ValueError,match='direct HTTPS'):
        import_sec(url,Store(tmp_path),'Example contact@example.com')


def test_sec_contact_required(tmp_path):
    with pytest.raises(ValueError,match='SEC_USER_AGENT'):
        import_sec('https://www.sec.gov/Archives/edgar/data/1/2/ex.htm',Store(tmp_path),'')
