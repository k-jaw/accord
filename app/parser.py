"""Text extraction with offsets into canonical extracted text (not original PDF bytes)."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, BadZipFile
from app.models import Chunk

MAX_BYTES = 20 * 1024 * 1024
MAX_CHARS = 500_000
ALLOWED = {'.pdf', '.docx', '.md', '.txt'}


def extract(name: str, content: bytes) -> tuple[str, list[Chunk], list[str]]:
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED:
        raise ValueError('Supported files: PDF, DOCX, Markdown, TXT.')
    if not content or len(content) > MAX_BYTES:
        raise ValueError('Upload a nonempty file up to 20 MB.')
    warnings, pages = [], []
    if suffix == '.pdf':
        import pdfplumber
        with pdfplumber.open(BytesIO(content)) as pdf:
            if len(pdf.pages) > 300:
                raise ValueError('PDF limit is 300 pages.')
            for number, page in enumerate(pdf.pages, 1):
                text = page.extract_text(layout=False) or ''
                # Tables are retained explicitly as well as in page text.
                tables = page.extract_tables()
                if tables:
                    text += '\n\n[Extracted tables]\n' + '\n'.join(
                        ' | '.join((cell or '').replace('\n', ' ') for cell in row)
                        for table in tables for row in table)
                if not text.strip():
                    warnings.append(f'Page {number} has no extractable text; OCR is required.')
                pages.append((number, text))
    elif suffix == '.docx':
        from docx import Document
        try:
            with ZipFile(BytesIO(content)) as archive:
                if sum(info.file_size for info in archive.infolist()) > 50 * 1024 * 1024:
                    raise ValueError('Expanded DOCX exceeds 50 MB.')
        except BadZipFile as exc:
            raise ValueError('Invalid DOCX file.') from exc
        document = Document(BytesIO(content))
        blocks = []
        for block in document.iter_inner_content():
            if hasattr(block, 'text'):
                blocks.append(block.text)
            else:
                blocks.extend(' | '.join(cell.text for cell in row.cells) for row in block.rows)
        pages = [(None, '\n\n'.join(blocks))]
    else:
        try:
            pages = [(None, content.decode('utf-8-sig'))]
        except UnicodeDecodeError as exc:
            raise ValueError('Text files must use UTF-8 encoding.') from exc
    text = '\n\n'.join(t for _, t in pages)
    if not text.strip():
        raise ValueError('No extractable text. Use OCR for scanned documents before uploading.')
    if len(text) > MAX_CHARS:
        raise ValueError('Extracted text exceeds 500,000 characters. Split the contract.')
    chunks, offset = [], 0
    for page, body in pages:
        start = 0
        while start < len(body):
            end = min(start + 1800, len(body))
            if end < len(body):
                boundary = body.rfind('\n', start + 900, end)
                if boundary > start:
                    end = boundary + 1
            segment = body[start:end]
            if segment.strip():
                chunks.append(Chunk(id=f'c{len(chunks)+1:04}', text=segment,
                                    page=page, start=offset+start, end=offset+end))
            if end == len(body):
                break
            start = end - 180
        offset += len(body) + 2
    return text, chunks, warnings
