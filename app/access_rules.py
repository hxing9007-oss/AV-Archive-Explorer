"""Compatibility facade; legacy entry points share the public request manager."""
from .sources import CrawlError,ChallengeError
USER_AGENT='AVMetadata/2.0 (+local metadata library)'

class AccessRules:
    def __init__(self,settings,cancelled):self.settings=settings;self.cancelled=cancelled
    def allowed(self,session,url,cookies):
        from .metadata import PublicFetcher,MetadataError
        from urllib.parse import urlsplit
        fetcher=PublicFetcher(proxy=self.settings.proxy,proxy_hosts=(urlsplit(url).hostname,),timeout=self.settings.request_timeout)
        try:return fetcher.allowed(url,self.cancelled)
        except MetadataError as caught:
            if caught.status in {401,403,429}:raise ChallengeError(str(caught)) from None
            raise CrawlError(str(caught)) from None
