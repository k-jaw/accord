"""Render the article's original architecture figure; requires Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
FONT = Path('/System/Library/Fonts/Supplemental/Georgia.ttf')
BOLD = Path('/System/Library/Fonts/Supplemental/Georgia Bold.ttf')
if not FONT.exists():
    raise SystemExit('Set FONT and BOLD to local Georgia font paths before rendering.')
image = Image.new('RGB', (1600, 1220), '#FBF9F8')
draw = ImageDraw.Draw(image)
dark, line = '#2A2F2F', '#04536F'

def font(size, bold=False):
    return ImageFont.truetype(str(BOLD if bold else FONT), size)

def text_center(x, y, value, size=25, bold=False, fill=dark):
    draw.text((x, y), value, font=font(size, bold), anchor='mm', fill=fill)

def box(rect, title, subtitle=None, fill='#FFFFFF', title_size=27):
    draw.rounded_rectangle(rect, radius=14, fill=fill, outline=line, width=2)
    x = (rect[0] + rect[2]) / 2
    y = (rect[1] + rect[3]) / 2
    text_center(x, y - (15 if subtitle else 0), title, title_size, True)
    if subtitle:
        text_center(x, y + 22, subtitle, 21)

def arrow(start, end, reverse=False):
    draw.line([start, end], fill=line, width=3)
    x, y = end
    sx, sy = start
    if sx == x:
        dy = -1 if y > sy else 1
        draw.polygon([(x, y), (x - 7, y + dy * 12), (x + 7, y + dy * 12)], fill=line)
    else:
        dx = -1 if x > sx else 1
        draw.polygon([(x, y), (x + dx * 12, y - 7), (x + dx * 12, y + 7)], fill=line)
    if reverse:
        arrow(end, start)

box((375, 45, 745, 125), 'Reviewer browser', 'Workbench and JSON export')
draw.rounded_rectangle((65, 180, 1045, 1110), radius=20, outline=line, width=3)
draw.text((95, 205), 'OCI Container Instances', font=font(30, True), fill=dark)
box((115, 275, 995, 365), 'FastAPI and Uvicorn', 'One application serves the UI and API')
arrow((560, 125), (560, 275), reverse=True)
box((115, 415, 530, 500), 'Extracted documents', 'Text, chunks and digests in SQLite', title_size=25)
box((580, 415, 995, 500), 'Versioned policy', 'Eight sample procurement rules', title_size=25)
draw.line([(560, 365), (560, 390), (322, 390)], fill=line, width=3)
draw.line([(560, 390), (787, 390)], fill=line, width=3)
arrow((322, 390), (322, 415))
arrow((787, 390), (787, 415))
box((115, 555, 995, 680), 'Three specialist agents',
    'Legal agent  |  Procurement agent  |  Security agent', fill='#F0F4F3', title_size=29)
arrow((322, 500), (322, 555))
arrow((787, 500), (787, 555))
box((1170, 525, 1540, 710), 'OCI Generative AI', 'Configured chat model', fill='#FDF3E4', title_size=27)
box((1120, 45, 1540, 180), 'OCI Container Registry',
    'OCIR: tagged application images', title_size=25)
draw.line([(1330, 180), (1330, 240)], fill=line, width=3)
arrow((1330, 240), (1045, 240))
text_center(1185, 266, 'Image pull', 19)
box((1120, 320, 1540, 455), 'OCI IAM',
    'Resource principal and policies', title_size=27)
arrow((995, 585), (1170, 585))
arrow((1170, 645), (995, 645))
text_center(1110, 565, 'Request', 17)
text_center(1110, 665, 'JSON', 17)
box((115, 750, 995, 860), 'Schema, policy and quotation checks',
    'Deterministic validation; bounded repair per agent', title_size=27)
arrow((555, 680), (555, 750))
box((115, 930, 995, 1050), 'Arbitration and saved reviews',
    'Deterministic aggregation; history and audit records', title_size=27)
arrow((555, 860), (555, 930))
draw.rounded_rectangle((1120, 825, 1540, 1085), radius=14, fill='#FFFFFF', outline='#89B2B0', width=2)
text_center(1330, 860, 'Optional adapters', 26, True)
for y, value in [(910, 'Object Storage ingestion'), (949, 'OCI embeddings'), (988, 'Oracle vector search')]:
    text_center(1330, y, value, 22)
text_center(1330, 1045, 'Not required for the pilot path', 19)
text_center(800, 1145, 'Network: OCI VCN, public subnet, and security-list ingress restricted to the tester.', 21)
text_center(800, 1185, 'The three agents share one configured model. Human sign-off remains an external step.', 21)
image.save(OUT / 'accord-architecture.png', optimize=True)
print(OUT / 'accord-architecture.png')
