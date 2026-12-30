"""Static first viewport of previously checked HTML. No scripts, cookies or external navigation."""
import base64
from time import monotonic
from urllib.parse import urlparse
import httpx
from .native import browser

def render(url,html,host,ip,robots):
    from playwright.sync_api import sync_playwright,Error
    try:
        with sync_playwright() as pw, httpx.Client(timeout=3,trust_env=False) as client:
            b=browser(pw)
            page=b.new_page(viewport=dict(width=1180,height=820),java_script_enabled=False,service_workers='block')
            deadline=monotonic()+10
            budget=[18,4000000]
            def serve(route):
                req=route.request
                try:
                    if req.is_navigation_request() and req.frame==page.main_frame and req.resource_type=='document' and not getattr(serve,'loaded',False):
                        serve.loaded=True
                        return route.fulfill(content_type='text/html; charset=utf-8',body=html)
                    u=urlparse(req.url)
                    if (req.resource_type not in ('stylesheet','image') or u.netloc!=urlparse(url).netloc or
                        u.scheme!=urlparse(url).scheme or monotonic()>deadline or min(budget)<=0 or
                        not robots.can_fetch('LeadFinderAI',req.url)):
                        return route.abort()
                    budget[0]-=1
                    with client.stream('GET',httpx.URL(req.url).copy_with(host=ip),headers={'Host':host,'Accept-Encoding':'identity'},extensions={'sni_hostname':host}) as r:
                        mime=r.headers.get('content-type','').split(';')[0]
                        if r.status_code!=200 or mime not in ('text/css','image/jpeg','image/webp','image/png'):
                            return route.abort()
                        data=bytearray()
                        for block in r.iter_raw(65536):
                            budget[1]-=len(block)
                            if budget[1]<0 or monotonic()>deadline:
                                return route.abort()
                            data.extend(block)
                        return route.fulfill(content_type=mime,body=bytes(data))
                except (ValueError,httpx.HTTPError,Error,OSError):
                    route.abort()
            page.route('**/*',serve)
            page.goto(url,wait_until='load',timeout=16000)
            raw=page.screenshot(type='jpeg',quality=78,timeout=5000)
            b.close()
            return 'data:image/jpeg;base64,'+base64.b64encode(raw).decode()
    except (Error,ImportError,OSError,RuntimeError):
        return ''
