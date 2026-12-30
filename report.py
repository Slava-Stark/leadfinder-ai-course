from io import BytesIO
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit
from triage import valid_url

def pdf(rows):
    for font,win,linux in [('LF','arial','DejaVuSans'),('LFB','arialbd','DejaVuSans-Bold')]:
        path=Path(f'C:/Windows/Fonts/{win}.ttf')
        if not path.exists():
            path=Path('/usr/share/fonts/truetype/dejavu')/(linux+'.ttf')
        pdfmetrics.registerFont(TTFont(font,str(path)))
    buf=BytesIO()
    c=Canvas(buf,pagesize=A4)
    c.setTitle('LeadFinder AI | Подборка компаний')
    def label(x,y,s,size=10,color='#182640',bold=False,width=490,url=None):
        font='LFB' if bold else 'LF'
        s=' '.join(str(s).split())
        if pdfmetrics.stringWidth(s,font,size)>width:
            while s and pdfmetrics.stringWidth(s+'…',font,size)>width:
                s=s[:-1]
            s+='…'
        c.setFillColor(color)
        c.setFont(font,size)
        c.drawString(x,y,s)
        if url and (valid_url(url) or (url.startswith('tel:+7') and url[5:].isdigit())):
            c.linkURL(url,(x,y-3,x+pdfmetrics.stringWidth(s,font,size),y+size+2),relative=0,thickness=0)
    pages=max(1,(len(rows)+4)//5)
    for page in range(pages):
        label(34,798,'LeadFinder AI',22,bold=True)
        label(397,800,f'Всего карточек   {len(rows)}     /     {page+1} из {pages}',10,'#4e45ac')
        label(34,773,'Синие ссылки открывают первоисточники. Отсутствие ссылки не доказывает отсутствие сайта.',9)
        for j,(x,niche,stamp) in enumerate(rows[page*5:page*5+5]):
            y=740-j*139
            c.setStrokeColor('#dce2f1');c.line(34,y+13,561,y+13)
            label(34,y-8,f'{page*5+j+1:02}',10,'#6152d5',True)
            label(64,y-8,x['name'],14,bold=True,width=320 if x.get('phone') else 485)
            if x.get('phone'):
                label(405,y-8,x['phone'],13,'#354ac0',True,150,'tel:'+x['phone'])
            label(64,y-26,'  ·  '.join(filter(None,[niche,x['city'],x['address'],stamp[:10]])),9,'#51617b')
            label(64,y-45,x.get('action','Нужна проверка'),11,'#12685b',True)
            reason=' · '.join(filter(None,[x.get('evidence'),*x.get('reasons',[])])) or 'Для оценки нужны дополнительные сведения.'
            for k,line in enumerate(simpleSplit(reason,'LF',9,474)[:2]):
                label(64,y-61-k*12,line,9)
            if x['site']:
                label(64,y-92,x['site'],10,'#354ac0',width=480,url=x['site'])
            elif 'sources' not in x:
                label(64,y-92,'Собственный сайт не подтверждён',9,'#51617b')
            for k,url in enumerate(list(dict.fromkeys(x['links']+x.get('profiles',[])))[:5]):
                label(64+k*99,y-110,x['sources'][k] if x.get('sources') else x['source'] if not k else url.split('/')[2],9,'#354ac0',True,95,url)
        if not rows or 'sources' not in rows[0][0] or any('OpenStreetMap' in row[0]['sources'] for row in rows):
            label(34,31,'© OpenStreetMap contributors · ODbL',9,'#354ac0',url='https://www.openstreetmap.org/copyright')
        c.showPage()
    c.save()
    return buf.getvalue()
