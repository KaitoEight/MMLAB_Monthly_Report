"""Members the admins add to the lab so that they count for the KPI, on top of the twelve founding members in the code.

They are kept in the database and put into the shared roster (mmlab_pipeline.members.DIRECTORY) of every process: the API
at start and after each change, and the mail worker before each round, so papers that name them are credited to them, they
can sign in, receive the reminder and appear on the NCS page.
"""
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from sqlalchemy import Column, Integer, JSON, String, Table, insert, select
import store
from mmlab_pipeline import members as roster

log = logging.getLogger('mmlab.members')
VN = timezone(timedelta(hours=7))
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}")
CONTROL = re.compile(r'[\x00-\x1f\x7f]')
MAX_ALIASES = 8
REFRESH_SECONDS = 10

added = Table('lab_members', store.meta, Column('id', Integer, primary_key=True), Column('name', String, nullable=False),
              Column('email', String, nullable=False, unique=True), Column('aliases', JSON, nullable=False),
              Column('added_by', String, nullable=False), Column('added_at', String, nullable=False))
_loaded = {'at': 0.0}


def is_added(member_id):
    return member_id not in {m['id'] for m in roster.BASE}


def refresh():
    """Read the added members and put them into the shared roster."""
    with store.engine.connect() as conn:
        rows = conn.execute(select(added)).mappings().all()
    roster.set_extra([{'id': r['id'], 'name': r['name'], 'aliases': list(r['aliases']), 'email': r['email']} for r in rows])
    _loaded['at'] = time.monotonic()


def refresh_if_stale():
    """Another process may have added someone; every request asks, the database is read every few seconds at most."""
    if time.monotonic() - _loaded['at'] >= REFRESH_SECONDS:
        refresh()


def clean(value, limit):
    return re.sub(r'\s+', ' ', CONTROL.sub(' ', str(value or ''))).strip()[:limit]


def add(name, email, aliases, user, reserved=()):
    """Raises ValueError with a message for the admin. The sign-in name is the part of the e-mail before @, so it must be new."""
    name, email = clean(name, 80), clean(email, 254).lower()
    aliases = [a for a in dict.fromkeys(clean(a, 80) for a in aliases) if a]
    if len(name) < 2:
        raise ValueError('Cần họ tên thành viên.')
    if not EMAIL.fullmatch(email):
        raise ValueError('Email không hợp lệ.')
    if len(aliases) > MAX_ALIASES:
        raise ValueError(f'Tối đa {MAX_ALIASES} tên trong bài báo.')
    username = email.split('@', 1)[0]
    with store.mutation() as conn:
        refresh()
        if any(m['email'] == email for m in roster.DIRECTORY):
            raise ValueError('Email này đã là thành viên.')
        if username in reserved or any(m['email'].split('@', 1)[0] == username for m in roster.DIRECTORY):
            raise ValueError(f'Tên đăng nhập "{username}" đã có người dùng. Dùng email khác.')
        next_id = max(m['id'] for m in roster.DIRECTORY) + 1
        conn.execute(insert(added).values(id=next_id, name=name, email=email, aliases=aliases, added_by=user,
                                          added_at=datetime.now(VN).isoformat(timespec='seconds')))
    refresh()
    log.info('%s added member %s (%s)', user, email, next_id)
    return next(m for m in roster.DIRECTORY if m['id'] == next_id)


def remove(member_id, user):
    """Only a member added in the app, and only while no report names them (a mistake in the e-mail, say).
    Someone who leaves is marked away instead, so that their reports keep their name."""
    if not is_added(member_id):
        raise PermissionError('Thành viên gốc của lab không xóa được; dùng "Tạm vắng" để ngừng tính KPI.')
    reports, _ = store.read_reports()
    if any(member_id in (r.get('memberIds') or []) or r.get('memberId') == member_id for r in reports):
        raise PermissionError('Thành viên này đã có báo cáo nên không xóa được; dùng "Tạm vắng" để ngừng tính KPI.')
    with store.mutation() as conn:
        if not conn.execute(added.delete().where(added.c.id == member_id)).rowcount:
            raise LookupError('Không có thành viên này.')
    refresh()
    log.info('%s removed added member %s', user, member_id)
