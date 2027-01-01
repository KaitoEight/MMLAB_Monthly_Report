"""Google sign-in for the predefined member accounts (ID token verified on the server)."""
import json
import os
from mmlab_pipeline.members import DIRECTORY

ISSUERS = ('accounts.google.com', 'https://accounts.google.com')


def client_id():
    return os.getenv('GOOGLE_CLIENT_ID', '').strip()


def enabled():
    return bool(client_id())


def member_emails():
    """Directory address per member, plus optional personal Gmail addresses.

    MEMBER_GOOGLE_EMAILS_JSON: {"<member id>": ["extra@gmail.com", ...]}
    """
    extra = json.loads(os.getenv('MEMBER_GOOGLE_EMAILS_JSON', '{}'))
    if not isinstance(extra, dict):
        raise ValueError('MEMBER_GOOGLE_EMAILS_JSON phải là object.')
    known = {str(m['id']) for m in DIRECTORY}
    if set(extra) - known:
        raise ValueError('MEMBER_GOOGLE_EMAILS_JSON có mã thành viên không tồn tại.')
    emails = {}
    for member in DIRECTORY:
        addresses = extra.get(str(member['id']), [])
        if isinstance(addresses, str):
            addresses = [addresses]
        for address in [member['email'], *addresses]:
            key = address.strip().casefold()
            if emails.setdefault(key, member) is not member:
                raise ValueError(f'Email Google {key} thuộc về nhiều thành viên.')
    return emails


def verify(credential):
    """Return the member whose Google account signed the token, or None."""
    from google.auth.transport import requests
    from google.oauth2 import id_token
    try:
        claims = id_token.verify_oauth2_token(credential, requests.Request(), client_id())
    except ValueError:
        return None
    if claims.get('iss') not in ISSUERS or claims.get('email_verified') is not True:
        return None
    return member_emails().get(str(claims.get('email', '')).strip().casefold())
