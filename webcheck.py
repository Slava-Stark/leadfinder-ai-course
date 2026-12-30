"""Bounded HTML-only checks, without scripts, redirects or third-party resources."""
from ipaddress import ip_address
from socket import getaddrinfo, SOCK_STREAM
from time import monotonic, sleep
from urllib.robotparser import RobotFileParser
from urllib.parse import urlparse
from collections import OrderedDict
import httpx
from triage import valid_url, external, audit

CACHE=OrderedDict()
AGENT='LeadFinderAI'
def target(url):
    p=urlparse(url)
    if not valid_url(url) or external(url) or p.port not in (None,443 if p.scheme=='https' else 80):
        raise ValueError
    host=p.hostname.encode('idna').decode()
    if host.endswith('.') or ':' in host or '%' in host or '@' in p.netloc:
        raise ValueError
    ips=[ip_address(x[4][0]) for x in getaddrinfo(host,443,type=SOCK_STREAM)]
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved or ip.version==6 and
                      (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip.exploded.startswith('0064:ff9b')) for ip in ips):
        raise ValueError
    return host,str(sorted(ips,key=lambda ip:ip.version)[0])

def read(client,url,host,ip,robots=False):
    pinned=httpx.URL(url).copy_with(host=ip)
    start=monotonic()
    with client.stream('GET',pinned,headers={'Host':host,'User-Agent':AGENT+'/0.4','Accept-Encoding':'identity'},
                       extensions={'sni_hostname':host}) as r:
        if robots and r.status_code in (404,410):
            return ''
        if r.status_code!=200:
            raise ValueError
        if not robots and 'text/html' not in r.headers.get('content-type',''):
            raise ValueError
        if r.headers.get('content-encoding','identity')!='identity':
            raise ValueError
        buf=bytearray()
        for block in r.iter_raw():
            buf.extend(block)
            if len(buf)>(512000 if robots else 1500000) or monotonic()-start>8:
                raise ValueError
        if robots and b'<html' in buf.lower():
            raise ValueError
        try:
            return buf.decode('utf-8-sig')
        except UnicodeDecodeError:
            return buf.decode('cp1251','replace')

def check(url,visual=False):
    key=urlparse(url).hostname
    cached=CACHE.get(key)
    if not visual and cached and monotonic()-cached[0]<900:
        return cached[2] if cached[1]==url else {'signals':['Повторный домен, нужна сверка']}
    result={'signals':['HTML не проверен. Качество неизвестно']}
    try:
        host,ip=target(url)
        with httpx.Client(timeout=5,trust_env=False,follow_redirects=False) as client:
            robots=read(client,urlparse(url).scheme+'://'+host+'/robots.txt',host,ip,True)
            parser=RobotFileParser()
            parser.parse(robots.splitlines())
            if parser.can_fetch(AGENT,url) and (parser.crawl_delay(AGENT) or 0)<=3 and not parser.request_rate(AGENT):
                sleep(3)
                html=read(client,url,host,ip)
                result=audit(html)
                if visual:
                    from parsers.snapshot import render
                    result['_screen']=render(url,html,host,ip,parser)
            else:
                result={'signals':['Пропуск по правилам сайта']}
    except (OSError,ValueError,httpx.HTTPError,httpx.InvalidURL,UnicodeError):
        pass
    if visual:
        return result
    CACHE[key]=(monotonic(),url,result)
    if len(CACHE)>100:
        CACHE.popitem(last=False)
    return result
