"""Conservative work identity; never rewrites source fields or individual roles."""
import re
from mmlab_pipeline.members import fold


JOURNAL_ALIASES = {'neurocomputing': 'Neurocomputing'}


def venue_key(venue):
    value = re.sub(r'\W+', '', fold(venue or ''))
    # Explicit journal aliases only. Ranking may be missing or conflicting;
    # it must not split one work. Never strip years from arbitrary venues.
    base = re.sub(r'(?:19|20)\d{2}$', '', value)
    return base if base in JOURNAL_ALIASES else value


def paper_key(title, venue):
    return re.sub(r'\W+', '', fold(title)), venue_key(venue)


def title_key(title):
    return re.sub(r'\W+', '', fold(title or ''))


def same_work(record, kind, title, venue=''):
    """Certainly the same work: kind and title match and, for a paper, the venue too (a workshop paper and its journal
    version may share a title)."""
    if record.get('type') != kind or title_key(record.get('title')) != title_key(title):
        return False
    return kind != 'Paper' or venue_key(record.get('venue')) == venue_key(venue)


def counted(record):
    """Counts for the dashboard and the reports: not deleted, and not a duplicate mail waiting to be confirmed."""
    return not record.get('deletedAt') and record.get('duplicateStatus') != 'pending'


def canonical_venue(venue):
    """Display recognized aliases consistently without modifying source records."""
    return JOURNAL_ALIASES.get(venue_key(venue), venue or '')
