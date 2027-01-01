"""R10 / P3, reference design for an unpowered fitting. Units are millimetres."""
import csv,json,sys,os,math,shutil
from pathlib import Path
from collections import Counter,defaultdict
import numpy as np
from shapely.geometry import Polygon,LineString
from shapely.affinity import translate
import fitz,ezdxf
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from ports import markers as get_ports
from nest import nest
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
R=ROOT/'revisions/R10'
GEN=R/'generated'
P2=GEN/'P2'
H=ROOT/'studies/heat_H02/cad'
sys.path.insert(0,str(R/'patterns'))
import output as p2
U=72/25.4
NAMES=['Основание','Опора у головы','Средняя опора','Опора у ног','Мат для выхода','Спинка','Поясничный клин','Левый валик','Правый валик','Дуга капюшона','Задняя стенка','Плечевая накидка','Перемычка','Створка для рук','Правая боковина','Левая боковина','Покрывало для ног','Торец у стоп']
mat=dict(outer='Лицевая ткань',technical='Техническая ткань',lining='Подкладка',webbing='Стропа 25 мм')
roles=dict(inside_guard='Внутренняя планка',zipper_facing='Обтачка молнии',curved_zipper_facing='Фигурная обтачка',storm_lap='Наружная планка',open_pull='Тяга',tube_sew_long_edges='Рукав',contact_tape_base='Основа ленты',hinge='Мягкая петля')
def load(path):return json.loads(path.read_text(encoding='utf8'))
def read(path):
    with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def save(path,val):path.write_text(json.dumps(val,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8')
def req(ok,*msg):
    if not ok:raise ValueError(msg)
def sizes(p):return np.ptp(p['cut_outline_mm'],axis=0)
def fmt(x):return ('%.1f'%x).removesuffix('.0').replace('.',',')
def size(p):return ' × '.join(map(fmt,sizes(p)))
def font():
    f=Path(os.environ.get('R10_FONT_DIR','/usr/share/fonts/truetype/dejavu'))
    for tag,key in [('D','DejaVuSans'),('B','DejaVuSans-Bold'),('S','DejaVuSerif'),('P2','DejaVuSans')]:
        fm.registerFont(TTFont(tag,str(f/(key+'.ttf'))))
def prep():
    items=load(P2/'pieces.json')
    wire=get_ports()
    byname={q['id']:q for q in items}
    names=dict(zip(dict.fromkeys(p['parent'] for p in items if p['role']=='shell'),NAMES,strict=True))
    axes={p['id']:p['axis'] for p in read(GEN/'inserts.csv')}
    active=[]
    for p in items:
        k=p['id']
        if k.startswith(('W03_','W04_','W05_','W06_')):continue
        active.append(p)
        p['num']=len(active)
        p['ports']=[m for m in wire if m['piece']==k]
        p['title']=names[p['parent']] if p['role']=='shell' else roles[p['role']]
        p['mirrored_v']=p['role']=='shell' and ((axes[p['parent']]=='Y')!=k.endswith('_B'))
        if k in ('K10_BRIDGE_A','K10_BRIDGE_B'):
            for i,pt in enumerate(p['grain_mm']):pt[1]=633.5+(1.5 if i==2 else 0)
        if p['mirrored_v']:
            def flip(a):return (np.array(a)*[1,-1]).tolist()
            for attr in ['sew_outline_mm','cut_outline_mm','grain_mm','uv_mm']:
                if attr in p:p[attr]=flip(p[attr])
            for m in p['marks']+p['paths']:m['uv_mm']=flip(m['uv_mm'])
            for m in p['ports']:
                for name in ['rect_mm','center_mm']:m[name]=flip(m[name])
        c=Polygon(p['cut_outline_mm']);s=Polygon(p['sew_outline_mm'])
        req(c.is_valid and s.is_valid and c.buffer(1e-5).covers(s),k,'polygon')
        req(c.covers(LineString(p['grain_mm'])),k,'grain')
        req(p['quantity']==1 and p['seam_allowance_mm']==(0 if p['material']=='webbing' else 12),k,'spec')
        for m in p['ports']:req(s.contains(Polygon(m['rect_mm'])) and m['reference_only'],'port',m['id'])
    req(len(active)==133 and sum(p['mirrored_v'] for p in active)==23,'piece count')
    n=0
    for seam in load(P2/'seams.json'):
        for seg in seam['segments']:
            directed=[]
            for side in 'ab':
                key,i=seg[side];p=byname[key];v=p['xyz_border_mm']
                arr=np.array([v[i],v[(i+1)%len(v)]])
                if not Polygon(p['sew_outline_mm']).exterior.is_ccw:arr=arr[::-1]
                directed.append(arr)
            req(np.allclose(directed[0],directed[1][::-1],rtol=0,atol=.00001),seam['id'],'seam handedness')
            n+=1
    req(n==709,'segments',n)
    cloth=[p for p in active if p['material']!='webbing']
    strips=[p for p in active if p['material']=='webbing']
    rolls=nest(cloth)
    req(len(cloth)==115 and len(strips)==18 and sum(sizes(p)[0] for p in strips)==3395,'fabric')
    for m,r in rolls.items():
        shapes=[]
        for pos in r['placements']:
            shape=translate(Polygon(byname[pos['id']]['cut_outline_mm']),*pos['translation_mm'])
            req(all(shape.distance(other)>=19.99999 for other in shapes),'spacing',m,pos)
            shapes.append(shape)
    return active,rolls
def num(p):return '%03d'%p['num']
def annotations(part):
    """Keep the note text clear of the cut, seam, other marks and leaders."""
    from shapely import box,union_all,prepare
    from shapely.geometry import Point
    c=Polygon(part['cut_outline_mm'])
    x0,y0,x1,y1=c.bounds
    obstacles=[c.boundary,Polygon(part['sew_outline_mm']).boundary,
               LineString(part['grain_mm'])]
    obstacles += [LineString(m['uv_mm']) for m in part['paths']]
    obstacles += [Point(m['uv_mm']).buffer(1.1) for m in part['marks']]
    obstacles += [Polygon(m['rect_mm']).buffer(9) for m in part['ports']]
    forbidden=union_all(obstacles)
    prepare(forbidden)
    offsets=sorted((dx*dx+dy*dy,dx,dy)
                   for sx in (1,-1) for sy in (1,-1)
                   for dx in (sx*(2+i*3) for i in range(8))
                   for dy in (sy*(3+j*3.75) for j in range(9)))
    labels=[]
    busy=[]
    for m in part['marks']:
        x,y=m['uv_mm']
        label=m['label']
        w=fm.stringWidth(label,'D',2.5)
        nearby=[(r,s) for ox,oy,r,s in busy if abs(ox-x)<100 and abs(oy-y)<100]
        for _,dx,dy in offsets:
            u,v=x+dx-(w if dx<0 else 0),y+dy-1
            a,b,d,e=u-.6,v-1,u+w+.6,v+2.9
            if a<x0-18 or b<y0-20 or d>x1+21 or e>y1+20:continue
            rect=box(a,b,d,e)
            if forbidden.intersects(rect):continue
            leader=LineString([(x,y),(x+dx,y+dy)])
            if any(rect.intersects(r) or rect.intersects(s) or leader.intersects(r)
                   for r,s in nearby):continue
            labels.append((u,v,w,label,m))
            busy.append((x,y,rect,leader))
            break
        else:
            raise ValueError(('Cannot place',part['id'],label))
    return labels

def sheet(c,p,i,x0,x1,count,page):
    lo,hi=np.min(p['cut_outline_mm'],0),np.max(p['cut_outline_mm'],0)
    w,h=max(230.,hi[1]-lo[1]+66),max(297.,x1-x0+132)
    c.setPageSize((w*U,h*U)); c.saveState(); c.scale(U,U)
    c.bookmarkPage('p'+str(page));c.addOutlineEntry(f"{num(p)}   {p['id']}   /   {i+1}",'p'+str(page))
    c.setFillColor('#253E37');c.setFont('B',4.8)
    c.drawString(12,h-13,f"{num(p)}   {p['id']}")
    c.setFont('B',3.35);c.drawRightString(w-12,h-13,f'P3    /    1:1    /    Лист {page} из 134')
    c.setFont('D',3.25)
    c.drawString(12,h-21,f"{p['title']}   •   {mat[p['material']]}   •   1 шт.   •   {size(p)} мм   •   припуск {p['seam_allowance_mm']:g} мм включён")
    for x,key,word in [(12,'CUT','Рез'),(39,'SEW','Шов'),(69,'FOLD','Сгиб'),(99,'NOTCH','Метка шва'),(142,'ATTACHMENT','Крепление'),(184,'GRAIN','Долевая')]:
        p2.path(c,[[x,h-28],[x+8,h-28]],key);c.drawString(x+10,h-29,word)
    c.drawString(12,h-37,'Печать 100 %. Бумага надписью вверх. Ткань изнанкой вверх. Метки переносить мелом.' if p['material']!='webbing' else 'Отрезать от стропы по длине. Надписи FIX и FREE указывают закреплённый и свободный концы.')
    c.setFillColor('#9B4026');c.setFont('B',3.05)
    if count>1:c.drawString(12,h-45,f'Часть {i+1} из 2. Совместить кресты, перекрытие 40 мм. На ткани дополнительного шва нет.')
    if p['ports']:c.drawString(12,h-45,'W — плоские выходы H02. Только разметка на пробном образце. Чехол не прорезать.')
    if p['id'] in ('F10_FOOT0_M','F10_FOOT1_M','F10_FOOT2_M','K10_BRIDGE_M'):
        c.drawString(12,h-45,'Оставить участок для вкладыша. Закрыть после примерки.')
    c.setLineWidth(.22);c.setStrokeColor('#273E35');c.line(12,14,112,14)
    for j in range(11):c.line(12+10*j,14,12+10*j,18 if j in (0,10) else 16)
    c.setFont('D',3.2);c.setFillColor('#273E35');c.drawString(12,21,'Контрольная линейка 100 мм')
    c.drawRightString(w-12,14,'Лежандр    /    макет без питания')
    for y in ([65.] if i else [])+([45+x1-x0-20] if i<count-1 else []):
        for x in [14,w-14]:
            c.line(x-4,y,x+4,y);c.line(x,y-4,x,y+4)
    box=c.beginPath();box.rect(0,45 if i else 23,w,x1-x0+(0 if i else 22)+(0 if i<count-1 else 24))
    c.clipPath(box,stroke=0);c.translate((w+hi[1]+lo[1])/2,45-x0);c.rotate(90)
    p2.path(c,p['cut_outline_mm'],'CUT',True)
    if p['seam_allowance_mm']:p2.path(c,p['sew_outline_mm'],'SEW',True)
    for m in p['paths']:p2.path(c,m['uv_mm'],m['layer'])
    p2.path(c,p['grain_mm'],'GRAIN')
    for x,y,length,label,m in annotations(p):
        col=p2.COLORS[m['layer']];pt=m['uv_mm']
        c.setStrokeColor(col);c.setFillColor(col);c.setLineWidth(.18)
        c.circle(*pt,1);c.line(*pt,x+length if x<pt[0] else x,y+1)
        c.setFont('D',2.5);c.drawString(x,y,label)
    for m in p['ports']:
        x,y=m['center_mm'];dx,dy=np.array(m['size_mm'])/2
        c.setLineWidth(.24);c.setStrokeColor('#94306A');c.setFillColor('#94306A')
        for s in [-1,1]:
            c.line(x+s*dx,y-dy,x+s*dx,y+dy)
            for t in [-1,1]:c.line(x+s*dx,y+t*dy,x+s*(dx-2),y+t*dy)
        c.line(x-1,y,x+1,y);c.line(x,y-1,x,y+1);c.setFont('B',2.6);c.drawCentredString(x,y+dy+3,m['id']+' REF')
    c.restoreState();c.showPage()
    return dict(page=page,num=num(p),piece=p['id'],width_mm=w,height_mm=h,x0=x0,x1=x1)
def actual(out,parts):
    pdf=out/'Lezhandr_P3_1to1.pdf'
    c=Canvas(str(pdf),invariant=1,pageCompression=1);c.setTitle('Лежандр  /  P3  /  Лекала для плоттера 1:1')
    pages=[]
    for p in parts:
        x0=min(x for x,y in p['cut_outline_mm']);x1=x0+sizes(p)[0]
        count=math.ceil((x1-x0)/4000);xx=np.linspace(x0,x1,count+1)
        p['sheet']=str(len(pages)+1)
        if count>1:p['sheet']+='–'+str(len(pages)+count)
        for i in range(count):
            pages.append(sheet(c,p,i,xx[i]-(20 if i else 0),xx[i+1]+(20 if i<count-1 else 0),count,len(pages)+1))
    c.save()
    req(len(pages)==134,'page count')
    with fitz.open(pdf) as doc:
        req(len(doc)==len(pages),'pdf count')
        found=defaultdict(Counter)
        for spec,page in zip(pages,doc):
            req(np.allclose([page.rect.width/U,page.rect.height/U],[spec['width_mm'],spec['height_mm']],atol=.005),'paper',spec)
            txt=page.get_text()
            found[spec["piece"]].update(txt.splitlines())
            req(spec['piece'] in txt,'title',spec)
            req(all(m['id']+' REF' in txt for m in parts[int(spec['num'])-1]['ports']),'ports')
            req(any(e[0]=='l' and abs((e[2]-e[1]).x/U-100)<.002 for d in page.get_drawings() for e in d['items']),'scale',spec)
    for part in parts:
        missing=Counter(m["label"] for m in part["marks"])-found[part["id"]]
        req(not missing,"missing annotations",part["id"],missing)
    return pages
