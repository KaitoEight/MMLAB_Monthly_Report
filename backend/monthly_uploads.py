"""Admin-only monthly document intake backed by the application database."""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path

from docx import Document
from fastapi import HTTPException
from sqlalchemy import Column, Integer, LargeBinary, String, Table, select

import store
import monthly_service
from monthly_report import validate_period
from monthly_layout import LAYOUT
from school_report import with_statistics

MAX_BYTES = 10 * 1024 * 1024
uploads = Table(
    'monthly_uploads', store.meta,
    Column('id', String, primary_key=True),
    Column('period', String, nullable=False),
    Column('name', String, nullable=False),
    Column('media_type', String, nullable=False),
    Column('size', Integer, nullable=False),
    Column('content', LargeBinary, nullable=False),
    Column('created_at', String, nullable=False),
)


def _kind(name: str, content: bytes) -> tuple[str, str]:
    ext = Path(name).suffix.lower()
    signatures = {
        '.pdf': (b'%PDF-', 'application/pdf'),
        '.png': (b'\x89PNG\r\n\x1a\n', 'image/png'),
        '.jpg': (b'\xff\xd8\xff', 'image/jpeg'),
        '.jpeg': (b'\xff\xd8\xff', 'image/jpeg'),
        '.gif': (b'GIF8', 'image/gif'),
        '.webp': (b'RIFF', 'image/webp'),
        '.docx': (b'PK\x03\x04', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
    }
    if ext not in signatures or not content.startswith(signatures[ext][0]):
        raise HTTPException(422, 'Chỉ nhận DOCX, PDF, PNG, JPG, GIF hoặc WebP đúng định dạng.')
    if ext == '.webp' and content[8:12] != b'WEBP':
        raise HTTPException(422, 'File WebP không hợp lệ.')
    return ext, signatures[ext][1]


def extract_tasks(content: bytes) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 2000 or sum(item.file_size for item in entries) > 30 * 1024 * 1024:
                raise HTTPException(413, 'DOCX quá lớn sau giải nén.')
            if 'word/document.xml' not in archive.namelist() or archive.getinfo('word/document.xml').file_size > 4 * 1024 * 1024:
                raise HTTPException(422, 'Không tìm thấy nội dung Word hợp lệ.')
        document = Document(io.BytesIO(content))
        lines = [p.text.strip() for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                lines.extend(cell.text.strip() for cell in row.cells)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, 'Không đọc được nội dung DOCX. Hãy lưu lại file Word rồi thử lại.') from exc
    if len(lines) > 3000:
        raise HTTPException(422, 'Tài liệu quá dài để tạo bản nháp tháng.')
    phase = 'done'
    skip = False
    tasks: dict[str, list[str]] = {'done': [], 'planned': []}
    seen = {'done': set(), 'planned': set()}
    for raw in lines:
        text = raw.strip().lstrip('•*- ').strip()
        if not text:
            continue
        lowered = text.casefold()
        marker = re.match(r'^(?:phần\s+)?([ab])\s*\.?\s*([12])\s*[:.]', lowered)
        if marker:
            phase = 'done' if marker.group(1) == 'a' else 'planned'
            skip = marker.group(2) == '2'  # The school's A2/B2 copy A1/B1.
            continue
        if re.match(r'^(?:phần\s+)?3\s*[:.]', lowered):
            skip = True
            continue
        phase_marker = re.match(r'^(đã|sẽ)\s*:\s*(.*)$', text, re.I)
        if phase_marker:
            phase = 'done' if phase_marker.group(1).casefold() == 'đã' else 'planned'
            skip = False
            text = phase_marker.group(2).strip()
            if not text:
                continue
        if skip or re.match(r'^(trường đại học|đơn vị:|ngày\s+\d|báo cáo công tác|kết quả tháng|với mỗi nhiệm vụ|đề nghị phần này|lưu ý đối chiếu|mã đơn vị|trưởng đơn vị|\(ký và ghi|nguyễn vinh tiệp$)', lowered):
            continue
        identity = re.sub(r'\s+', ' ', text.casefold()).rstrip('.; ')
        if identity not in seen[phase]:
            seen[phase].add(identity)
            tasks[phase].append(text)
    return '\n'.join(tasks['done']), '\n'.join(tasks['planned'])


def save(period: str, name: str, content: bytes) -> dict:
    validate_period(period)
    if not content or len(content) > MAX_BYTES:
        raise HTTPException(413, 'File phải có nội dung và không quá 10 MB.')
    name = Path(name.replace('\\', '/')).name[:200]
    if not name or name in ('.', '..'):
        raise HTTPException(422, 'Tên file không hợp lệ.')
    ext, media_type = _kind(name, content)
    done, planned = extract_tasks(content) if ext == '.docx' else ('', '')
    ident = hashlib.sha256(period.encode() + b'\0' + content).hexdigest()
    with store.mutation() as conn:
        if conn.execute(select(uploads.c.id).where(uploads.c.id == ident)).first():
            return {'id': ident, 'period': period, 'name': name, 'duplicate': True,
                    'done': done, 'planned': planned, 'mediaType': media_type, 'added': False}
        conn.execute(store.insert(uploads).values(id=ident, period=period, name=name,
            media_type=media_type, size=len(content), content=content, created_at=store.now()))
        if ext == '.docx' and (done or planned):
            report = monthly_service.read_draft(period, conn)
            sections = dict(report['sections'])
            for key, incoming in (('a1', done), ('b1', planned)):
                current = sections.get(key, '').splitlines()
                known = {line.casefold().strip() for line in current}
                current.extend(line for line in incoming.splitlines() if line.casefold().strip() not in known)
                sections[key] = '\n'.join(current)
                if len(sections[key]) > 100000:
                    raise HTTPException(413, 'Nội dung bản nháp tháng quá dài.')
            sections['a2'], sections['b2'] = sections['a1'], sections['b1']
            report.update(sections=sections, revision=report['revision'] + 1,
                          customized=True, layoutVersion=LAYOUT)
            report = with_statistics(report)
            stmt = store.insert(monthly_service.drafts).values(
                period=period, payload=report, revision=report['revision'])
            conn.execute(stmt.on_conflict_do_update(index_elements=['period'], set_={
                'payload': stmt.excluded.payload, 'revision': stmt.excluded.revision}))
    return {'id': ident, 'period': period, 'name': name, 'duplicate': False,
            'done': done, 'planned': planned, 'mediaType': media_type,
            'added': bool(ext == '.docx' and (done or planned))}


def list_files(period: str | None = None) -> list[dict]:
    if period is not None:
        validate_period(period)
    with store.engine.connect() as conn:
        stmt = select(uploads.c.id, uploads.c.period, uploads.c.name,
                      uploads.c.media_type, uploads.c.size, uploads.c.created_at)
        if period:
            stmt = stmt.where(uploads.c.period == period)
        rows = conn.execute(stmt.order_by(uploads.c.created_at.desc()).limit(500)).mappings().all()
    return [{'id': r['id'], 'period': r['period'], 'name': r['name'],
             'mediaType': r['media_type'], 'size': r['size'], 'createdAt': r['created_at']}
            for r in rows]


def read(ident: str) -> dict:
    with store.engine.connect() as conn:
        row = conn.execute(select(uploads).where(uploads.c.id == ident)).mappings().first()
    if not row:
        raise HTTPException(404, 'Không tìm thấy tài liệu.')
    return dict(row)
