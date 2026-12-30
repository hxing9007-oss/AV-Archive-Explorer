"""Stop optional cross-source comparisons after enough usable websites respond."""
from urllib.parse import urlsplit


class UsefulSites:
    def __init__(self, limit=3):
        self.limit = limit
        self.sites = []

    def record(self, url, fallback=''):
        try: host = urlsplit(url or '').hostname
        except ValueError: host = None
        host = (host or fallback).lower().removeprefix('www.')
        if host and host not in self.sites and not self.reached:
            self.sites.append(host)

    @property
    def reached(self):
        return len(self.sites) >= self.limit

    def public(self):
        return {'useful_site_count': len(self.sites), 'source_limit': self.limit,
                'source_limit_reached': self.reached}
