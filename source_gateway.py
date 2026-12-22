"""Read official PDF attachments through the public Reader. No key is sent."""
import threading
import time
from urllib.parse import parse_qs,urlsplit

import requests

from crawl import BOARDS

class GatewayError(RuntimeError):
    """A public-loggable error that never contains request headers or keys."""

class PageMissing(GatewayError):
    """The school's own server answered 404 for this page."""

_CACHE={}
_LOCK=threading.Lock()

def clear_cache():
    with _LOCK:_CACHE.clear()

def _validate_pdf_url(url):
    try:
        p=urlsplit(url);q=parse_qs(p.query)
        board=any((p.hostname,p.path)==(urlsplit(v[1]).hostname,urlsplit(v[1]).path) for v in BOARDS.values())
        good=board and p.scheme=='https' and not p.username and not p.password and p.port in (None,443)
        good=good and len(q.get('mode',[]))==1 and q['mode'][0] in ('download','file-download')
        good=good and len(q.get('articleNo',[]))==1 and q['articleNo'][0].isdigit()
        good=good and len(q.get('attachNo',[]))==1 and q['attachNo'][0].isdigit()
    except (TypeError,ValueError):good=False
    if not good:raise GatewayError('PDF URL is outside the official attachment allowlist')

def _fetch_pdf(url):
    from reader_gateway import READER,_pace
    _validate_pdf_url(url)
    for attempt in range(3):
        _pace()
        try:
            r=requests.get(READER+url,headers={'Accept':'application/json','X-No-Cache':'true','X-Timeout':'30'},timeout=(10,60),allow_redirects=False)
        except requests.RequestException as exc:
            if attempt<2:time.sleep(2**attempt);continue
            raise GatewayError('PDF reader network error: '+type(exc).__name__) from None
        if r.status_code in (422,429,500,502,503,504) and attempt<2:time.sleep(10);continue
        if r.status_code!=200:raise GatewayError('PDF reader HTTP '+str(r.status_code))
        try:page=r.json()['data'];text=page['content']
        except (ValueError,KeyError,TypeError):raise GatewayError('PDF reader returned an invalid response') from None
        if page.get('url')!=url or page.get('httpStatus')!=200:raise GatewayError('PDF reader did not confirm the official attachment')
        if not isinstance(text,str) or not text.strip():raise GatewayError('PDF reader returned no readable attachment text')
        return text
    raise GatewayError('PDF reader retries exhausted')

def fetch_pdf_text(url):
    with _LOCK:cached=_CACHE.get(url)
    if cached is None:
        try:cached=_fetch_pdf(url)
        except GatewayError as exc:cached=exc
        with _LOCK:_CACHE[url]=cached
    if isinstance(cached,GatewayError):raise cached
    return cached
