"""Opt-in public corpus ingestion. Run from repo root using python -m scripts.import_public."""
import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from app.parser import extract
from app.store import Store, now

ROOT = Path(__file__).resolve().parents[1]
CUAD_URL = 'https://huggingface.co/datasets/theatticusproject/cuad/resolve/main/CUAD_v1/CUAD_v1.json'
CUAD_ATTRIBUTION = 'CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review. Hendrycks et al., 2021. The Atticus Project. CC BY 4.0.'


def download(url, destination, user_agent='ACRCR research demo', max_bytes=60*1024*1024, follow_redirects=True):
    with httpx.stream('GET', url, headers={'User-Agent': user_agent}, timeout=60,
                      follow_redirects=follow_redirects) as response:
        response.raise_for_status()
        data = bytearray()
        for part in response.iter_bytes():
            data.extend(part)
            if len(data) > max_bytes:
                raise ValueError('Download exceeds size limit.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return bytes(data)


def import_cuad(path, store, limit=10):
    data = json.loads(path.read_text())
    count, annotations = 0, []
    for contract in data['data'][:limit]:
        contexts = [p['context'] for p in contract['paragraphs']]
        text, chunks, warnings = extract('contract.txt', '\n\n'.join(contexts).encode())
        doc = store.add_document(contract['title']+'.txt', text, chunks, warnings,
                                 source='CUAD:'+contract['title'], kind='contract')
        for paragraph in contract['paragraphs']:
            context = paragraph['context']
            for qa in paragraph['qas']:
                # Official IDs and question labels are retained, not remapped to policy.
                for number, answer in enumerate(qa.get('answers', [])):
                    quote, start = answer['text'], answer['answer_start']
                    if start < 0 or context[start:start+len(quote)] != quote:
                        raise ValueError(f"Invalid CUAD answer offset: {qa['id']}")
                    ref_text, ref_chunks, ref_warnings = extract('clause.txt', quote.encode())
                    store.add_document(f"{contract['title']} — {qa['id']} — {number}.txt",
                        ref_text, ref_chunks, ref_warnings, source='CUAD:'+qa['id'], kind='reference')
                annotations.append({'document_id': doc['id'], 'question_id': qa['id'],
                    'question': qa['question'], 'is_impossible': qa.get('is_impossible', False),
                    'context_sha256': hashlib.sha256(context.encode()).hexdigest(),
                    'answers': qa.get('answers', [])})
        count += 1
    manifest = {'source_url': CUAD_URL, 'download_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'attribution': CUAD_ATTRIBUTION, 'imported_at': now(), 'contracts': count,
                'annotations': annotations, 'usage': 'Extraction benchmark and reference only; not a compliance oracle.'}
    out = ROOT/'data/public/cuad-manifest.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2))
    return count


def import_sec(url, store, user_agent):
    parsed = urlparse(url)
    if (parsed.scheme != 'https' or parsed.hostname != 'www.sec.gov' or parsed.port not in (None, 443)
        or parsed.username or parsed.password or parsed.query or parsed.fragment
        or not re.fullmatch(r'/Archives/edgar/data/\d+/\d+/[A-Za-z0-9_.-]+\.(?:htm|html|txt|pdf)', parsed.path)):
        raise ValueError('Provide a direct HTTPS www.sec.gov/Archives/edgar/data/... exhibit URL.')
    if not user_agent or not re.search(r'\S+@\S+\.\S+', user_agent):
        raise ValueError('Set SEC_USER_AGENT to your organization name and contact email.')
    # Serial, opt-in downloads at at most 2 requests/second. No retry on 403/429.
    time.sleep(.5)
    suffix = Path(parsed.path).suffix
    path = ROOT/'data/public/sec'/(hashlib.sha256(url.encode()).hexdigest()[:16]+suffix)
    content = path.read_bytes() if path.exists() else download(url, path, user_agent, 20*1024*1024, False)
    if suffix in ('.htm', '.html'):
        soup = BeautifulSoup(content, 'html.parser')
        for element in soup(['script', 'style', 'head']):
            element.decompose()
        # Preserve HTML table rows as text, as well as document paragraphs.
        for row in soup.find_all('tr'):
            row.replace_with('\n'+' | '.join(cell.get_text(' ', strip=True) for cell in row.find_all(['td', 'th']))+'\n')
        content = soup.get_text('\n', strip=True).encode()
        name = Path(parsed.path).stem+'.txt'
    else:
        name = Path(parsed.path).name
    text, chunks, warnings = extract(name, content)
    doc = store.add_document(name, text, chunks, warnings, 'SEC:'+url, 'contract')
    manifest = {'source_url': url, 'download_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'document_id': doc['id'], 'imported_at': now(),
                'usage': 'Public filed exhibit; not a validated MSA/SOW classification or corporate policy.'}
    path.with_suffix('.manifest.json').write_text(json.dumps(manifest, indent=2))
    return doc['id']


def main():
    load_dotenv(ROOT/'.env')
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--cuad', type=Path, help='Local official SQuAD-style CUAD_v1.json')
    group.add_argument('--download-cuad', action='store_true', help='Download the official ~40 MB CUAD JSON')
    group.add_argument('--sec-url', help='Direct SEC filing exhibit URL; use EDGAR to select an MSA/SOW')
    parser.add_argument('--limit', type=int, default=10, help='CUAD contracts to import (default 10)')
    args = parser.parse_args()
    if args.limit < 1 or args.limit > 510:
        parser.error('--limit must be between 1 and 510')
    store = Store(os.getenv('ACRCR_DATA_DIR', str(ROOT/'.runtime')))
    if args.sec_url:
        print('Imported SEC document:', import_sec(args.sec_url, store, os.getenv('SEC_USER_AGENT', '')))
    else:
        path = args.cuad or ROOT/'data/public/CUAD_v1.json'
        if args.download_cuad and not path.exists():
            download(CUAD_URL, path)
        print('Imported CUAD contracts:', import_cuad(path, store, args.limit))
        print(CUAD_ATTRIBUTION)

if __name__ == '__main__':
    main()
