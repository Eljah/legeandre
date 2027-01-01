"""A3 pattern atlas. Dimensions and orientation taken directly from the P3 plot."""
import numpy as np
from reportlab.lib.colors import HexColor
from shapely.geometry import Polygon
from kit import Canvas,U,mat,num,size,sizes,fmt,load,P2,read,req,fm
from view import draw,colors,mix,shade
paper='#FCF9F2';ink='#243D37';body='#383630';muted='#625F54';edge='#C7C2B3';red='#994329';blue='#315B73';pale='#F1EDE2';green='#3B695C'
def text(x,y,t,n=3.5,f='D',c=body,a='l'):
    t=str(t)
    w=fm.stringWidth(t,f,n);xx=x-{'c':.5,'r':1,'l':0}[a]*w
    if xx<3 or xx+w>417 or y>295:raise ValueError((pg,t,xx,w,y))
    C.setFillColor(HexColor(c));C.setFont(f,n);C.drawString(xx,297-y,t)
def para(x,y,w,t,n=3.35,f='D',c=body,step=1.42):
    s=''
    for z in t.split():
        t0=(s+' '+z).strip()
        if fm.stringWidth(t0,f,n)>w:
            text(x,y,s,n,f,c);s=z;y+=n*step
        else:s=t0
    if s:text(x,y,s,n,f,c);y+=n*step
    return y
def box(x,y,w,h,c):
    C.setFillColor(HexColor(c));C.rect(x,297-y-h,w,h,fill=1,stroke=0)
def line(x,y,u,v,c=edge,t=.23,d=()):
    C.setDash(d);C.setStrokeColor(HexColor(c));C.setLineWidth(t);C.line(x,297-y,u,297-v);C.setDash([])
def dot(x,y,r,c):
    C.setFillColor(HexColor(c));C.circle(x,297-y,r,stroke=0,fill=1)
def path(v,c,t,fill=None,d=(),closed=False):
    q=C.beginPath()
    for j,(x,y) in enumerate(v):(q.lineTo if j else q.moveTo)(x,297-y)
    if closed:q.close()
    if fill:C.setFillColor(HexColor(fill))
    C.setStrokeColor(HexColor(c));C.setLineWidth(t);C.setDash(d);C.drawPath(q,fill=int(bool(fill)),stroke=1);C.setDash([])
def tag(x,y,s,c=red):text(x,y,s.upper(),3.1,'B',c)
def page(typ,title,foot,small=''):
    global pg
    if pg:C.showPage()
    pg+=1
    C.scale(U,U);C.setLineCap(1);C.setLineJoin(1)
    C.bookmarkPage('p'+str(pg));C.addOutlineEntry(title,'p'+str(pg))
    box(0,0,420,297,paper)
    tag(14,12,'Лежандр     /     R10   +   H02',ink);text(406,12,typ.upper(),3.15,'B',red,'r')
    line(14,16,406,16)
    text(14,31,title,9.4,'S',ink)
    if small:text(406,30,small,3.8,'B',green,'r')
    line(14,280,406,280)
    text(14,288,foot,3.05,'D',muted)
    text(406,288,'P3     /     01.01.2027      •      %02d'%pg,3.15,'B',ink,'r')
def arrow(x1,y1,x2,c=ink):
    line(x1,y1,x2,y1,c,.36)
    for dy in (-.85,.85):line(x2-1.8,y1+dy,x2,y1,c,.36)
def theme(p):
    if p['role']=='shell':return colors[p['parent'][0]]
    return dict(outer='#D7A275',lining='#B0B6A1',technical='#819DA6',webbing='#BD9265')[p['material']]
def pattern(p,x,y,sc,detail=True,mini=False):
    # The paper y axis points down. All pattern data remain Cartesian.
    a=np.array(p['cut_outline_mm']);s=np.array(p['sew_outline_mm'])
    left=a[:,0].min();top=a[:,1].max()
    def tr(v):return (np.asarray(v)-[left,top])*[1/sc,-1/sc]+[x,y]
    color=theme(p)
    path(tr(a),shade(color,.48),.18 if mini else .39,mix(color,paper,.47),closed=True)
    if mini:
        for path1 in p['paths']:
            if path1['layer']=='FOLD':path(tr(path1['uv_mm']),green,.17,None,(1,.5))
        return
    path(tr(s),shade(color,.53),.23,mix(color,paper,.67),(1.9,.95),True)
    if detail:
        for pp in p['paths']:
            fold=pp['layer']=='FOLD'
            path(tr(pp['uv_mm']),green if fold else blue,.33,None,(3,1,.5,1) if fold else ())
        for m in p['marks']:
            dot(*tr(m['uv_mm']),.34 if sc>14 else .43,red if m['layer']=='NOTCH' else blue)
        for m in p['ports']:dot(*tr(m['center_mm']),.65,'#9F2264')
    g=tr(p['grain_mm']);w=g[1,0]-g[0,0]
    if w>2:arrow(*g[0],g[1,0],ink)
def item(i,x,y,sc):
    p=P[i];w,h=sizes(p)/sc
    req(x+w<=290 and y+h<=273,'fit',i,x+w,y+h)
    pattern(p,x,y,sc)
    text(x,y-2.6,num(p),3.38,'B',ink)
    if w>=48:text(x+11,y-2.6,p['id'],3.04,'D',muted)
    bounds.append((x,y-6,x+w,y+h,i))
def cover():
    page('Раскрой по модели    /    обзор','Лежандр. Раскрой чехлов','Пробный макет без питания. Габариты реза в миллиметрах. Полный размер — в отдельном файле 1:1.','18 чехлов     /     133 детали')
    line(168,40,168,271)
    tag(14,45,'Мягкие модули в разборе')
    draw(C,12,297-188,151,137,True)
    tag(181,45,'Основные формы лекал    /    1:16')
    for i,x,baseline,lab in [(30,181,126,'Дуга'),(33,244,126,'Задник'),(19,307,126,'Спинка'),(24,366,126,'Валик'),
        (36,181,181,'Плечи'),(54,244,181,'Стопы'),(46,307,181,'Боковина'),(22,366,181,'Клин'),
        (1,181,256,'Основание'),(23,319,256,'Левый валик')]:
        p=P[i];w,h=sizes(p)/16
        pattern(p,x,baseline-h,16,False)
        text(x,baseline+6,num(p)+'   '+lab,3.35,'B',ink)
        text(x,baseline+11.4,size(p),3.2,'D',muted)
    line(14,192,155,192)
    for j,(t,v) in enumerate([('Детали оболочек','55'),('Планки, обтачки и рукава','60'),('Отрезки стропы','18')]):
        text(14,203+j*9,t,4.1,'D',body);text(155,203+j*9,v,4.6,'B',ink,'r')
    line(14,228,155,228)
    para(14,239,141,'Сплошная линия — рез, пунктир — шов. Припуск 12 мм уже включён. Стропа режется без припуска. Стрелка показывает долевую.',3.75)
    text(14,267,'Ткань изнанкой вверх. По одной детали каждого номера.',3.55,'B',red)
def legend():
    for x,t,c,d in [(14,'Рез',ink,()),(45,'Шов',muted,(1.6,.9)),(78,'Крепление',blue,())]:
        line(x,273,x+9,273,c,.45,d);text(x+12,274,t,3.1,'D',muted)
    dot(130,273,.73,red);text(134,274,'Метка шва',3.1,'D',muted)
    arrow(170,273,182);text(186,274,'Долевая',3.1,'D',muted)
    dot(223,273,.85,'#9F2264');text(227,274,'Выход H02',3.1,'D',muted)
def panel(title,sc,layout,remark,focus=None):
    bounds.clear()
    first=min(i for i,x,y in layout);last=max(i for i,x,y in layout)
    page('Лекала    /    %03d – %03d'%(first,last),title,'Во всех размерах учтён припуск 12 мм. Совмещайте одноимённые метки с листов 1:1. Номера в таблице относятся к отдельному файлу для плоттера.',f'1:{sc}  на А3   /   мм')
    for i,x,y in layout:item(i,x,y,sc)
    for j,(x,y,x2,y2,i) in enumerate(bounds):
        for u,v,u2,v2,k in bounds[:j]:
            req(x2<=u or x>=u2 or y2<=v or y>=v2,'overlap',i,k)
    line(294,39,294,274)
    ids=sorted(i for i,x,y in layout)
    groups=tuple(dict.fromkeys(P[i]['parent'] for i in ids))
    draw(C,304,297-101,99,61,False,tuple(focus or groups))
    text(355,108,'Вид узла в сборке',3.1,'D',muted,'c')
    box(301,115,105,10,ink)
    for x,s in [(304,'№'),(321,'Габарит реза, мм'),(387,'Лист')]:text(x,121.5,s,3.15,'B','#FFFFFF')
    y=125
    for j,i in enumerate(ids):
        p=P[i]
        if j%2==0:box(301,y,105,9.4,pale)
        text(304,y+6.1,num(p),3.25,'B',ink);text(321,y+6.1,size(p),3.32);text(387,y+6.1,p['sheet'],3.25,'D',muted)
        y+=9.4
    y+=11
    tag(302,y,'Порядок сборки')
    y=para(302,y+7,102,remark,3.45)
    req(y<278,'note',title,y)
    legend()
    panel_ids.extend(ids)
def panels():
    panel('Оболочка основания',10,[(1,48,51),(2,48,162),(3,48,256),(4,170,256)],
          'Вставьте SV001 в шов J001. Торцы 003 и 004 соединяют обе полосы основания. Три точки на детали 001 отмечают выходы H02. Проверьте их на лоскуте с молнией. Не прорезайте чехол.')
    panel('Нижние опоры',10,[(5,16,49),(6,202,59),(7,202,94),(8,16,148),(9,202,138),(10,202,155),(11,16,173),(12,202,196),(13,202,233)],
          'Все девять деталей из технической ткани. Сохраните разрывы между опорами для полозьев. Оставьте участок шва открытым до установки каждого вкладыша.')
    panel('Мат для выхода',6,[(14,29,51),(15,42,221),(16,164,221)],'Соедините торцы с полосой 014 по меткам J017 и J018. Вшейте SV002 и закройте её планкой 057. Перед примеркой пристегните мат к правой стороне основания по линии MAT_R.')
    panel('Спинка и поясничный клин',10,[(17,24,49),(18,23,154),(19,97,154),(20,176,154),(21,234,154),(22,234,204)],
          'На спинке предусмотрена молния SV003, на клине — SV004. Соедините чехлы по BACK_CENTER. Место кассеты предусмотрено внутри спинки. Три метки на 017 относятся только к образцу H02.')
    panel('Опоясывающие валики',8,[(23,17,50),(24,207,66),(25,253,66),(26,17,164),(27,207,182),(28,253,182)],
          'Полоса 023 относится к левому борту, 026 — к съёмному правому. Не переставляйте их местами. Примерьте две тяги Z05a и Z05b по отдельности. Наконечники должны оставаться свободными.')
    panel('Капюшон и задняя стенка',21,[(29,16,54),(30,20,110),(31,84,110),(33,161,110),(34,228,110),(32,16,201)],
          'Полоса 029 длиннее пяти метров. На плоттере соедините листы 29 и 30 по крестам с перекрытием 40 мм. На ткани это единая полоса. Соедините задник с капюшоном молнией Z02. Фигурная обтачка 093 отворачивается внутрь.')
    panel('Плечи и перемычка',12,[(35,18,57),(36,27,106),(37,149,106),(38,27,186),(39,125,186),(40,174,186)],
          'У плечевого чехла короткая сервисная молния SV009. К перемычке 038 пришейте щёчки по BROW_L и BROW_R. Плечевой блок остаётся съёмным. Соединения щёчек с ним обозначены K_S_L и K_S_R.')
    panel('Створка над руками и боковины',6,[(41,20,56),(42,76,53),(43,184,53),(44,76,88),(45,107,102),(46,107,190),(47,182,88),(48,212,102),(49,212,190)],
          'Левый сгиб K_L соберите на детали 108, правый разъём K_R — на 099 и 100. Не зашивайте створку до установки вкладыша. На примерке удерживайте её рукой. Откидывать влево от клавиатуры.')
    panel('Укрытие ног и торец',9,[(50,16,53),(51,169,55),(52,169,83),(54,169,115),(55,169,173),(53,17,231)],
          'Полосу 050 соедините с двумя торцами 051 и 052. Расположите край укрытия под столиком. Рабочие молнии Z01 и Z06 оставьте разъёмными. Узлы TOE и TOE_BASE удерживают отдельную подушку у стоп.')
    req(sorted(panel_ids)==list(range(1,56)),'shell coverage')
bounds=[];panel_ids=[]
def atlas(out,parts,rolls):
    global C,P,pg,idx
    P={p['num']:p for p in parts};idx={p['id']:p for p in parts}
    pg=0;panel_ids.clear()
    C=Canvas(str(out/'Lezhandr_P3_Atlas_RU.pdf'),pagesize=(420*U,297*U),invariant=1,pageCompression=1)
    C.setTitle('Лежандр  /  P3  /  Карта раскроя по модели R10 и H02')
    cover();panels();extras();roll_pages(rolls);pair_page();port_page();howto();overview(rolls)
    C.save()

def extras():
    pages=[
      (56,73,'Планки сервисных молний и узел Z01','Внутреннюю планку сложите вдоль. После обработки концов оставьте по 20 мм за ограничителями молнии.'),
      (74,95,'Крепления плеч, бортов и задника','Для Z02 прямая обтачка 092 идёт на полосу дуги, фигурная 093 — на заднюю стенку. Отверните обтачку внутрь.'),
      (96,114,'Крепления створки и капюшона','Короткие тяги крепятся одним концом. У петли 108 края связывают створку и левую боковину.'),
      (115,133,'Крепления основания и рукава','У W07 два участка. Сохраните доступ к разъёму между 132 и 133. Рукава 130–133 предназначены для мягких имитаторов.')]
    covered=[]
    for lo,hi,title,info in pages:
        page(f'Комплектующие    /    {lo:03d} – {hi:03d}',title,info,'по 1 шт.    /    мм')
        box(14,41,392,10,ink)
        for x,t in [(17,'№'),(33,'Обозначение'),(119,'Деталь'),(174,'Материал'),(229,'Габарит реза'),(281,'Лист 1:1'),(316,'Контур в своём масштабе')]:
            text(x,47.5,t,3.2,'B','#ffffff')
        h=210/(hi+1-lo)
        for j,k in enumerate(range(lo,hi+1)):
            p=P[k];y=51+h*j
            covered.append(k)
            if j%2==0:box(14,y,392,h,pale)
            for x,t,f,n in [(17,num(p),'B',3.25),(33,p['id'],'D',3.28),(119,p['title'],'D',3.4),(174,mat[p['material']],'D',3.3),(229,size(p),'B',3.3),(283,p['sheet'],'D',3.35)]:
                text(x,y+h/2+1.1,t,n,f,ink if f=='B' else body)
            w0,h0=sizes(p);sc=max(w0/86,h0/(h-3.2))
            pattern(p,359-w0/sc/2,y+(h-h0/sc)/2,sc,False,True)
        line(14,261,406,261)
        text(14,271,'Зелёный пунктир показывает сгиб. Припуск на ткани 12 мм включён. Стропу отрезайте по указанной длине без припуска.',3.55,'D',green)
    req(covered==list(range(56,134)),'extra parts')
def roll_pic(layout,x,y,sc,start,end):
    from shapely.geometry import box as clip
    from view import each
    height=layout['width_mm'];w=(end-start)/sc;h=height/sc
    region=clip(start,0,end,height)
    box(x,y,w,h,'#ffffff')
    for u in (0,h):line(x,y+u,x+w,y+u,ink,.25)
    for u in (0,w):line(x+u,y,x+u,y+h,ink,.25)
    for u in [layout['selvedge_mm']/sc,h-layout['selvedge_mm']/sc]:line(x,y+u,x+w,y+u,edge,.16,(1,.7))
    def coord(px,py):return x+(px-start)/sc,y+(height-py)/sc
    for q in layout['placements']:
        p=idx[q['id']]
        poly=Polygon(np.array(p['cut_outline_mm'])+q['translation_mm'])
        section=region.intersection(poly)
        if section.area<.01:continue
        col=theme(p)
        for geom in each(section):
            path([coord(*point) for point in geom.exterior.coords],shade(col,.50),.18,mix(col,paper,.42),closed=True)
        geom=max(each(section),key=lambda g:g.area)
        for size0 in (3.45,2.8,2.28,1.9,1.56):
            b=geom.buffer(-.49*size0*sc)
            if b.is_empty:continue
            s=b.representative_point()
            dx=fm.stringWidth(num(p),'B',size0)*.54*sc;dy=.44*size0*sc
            rect=clip(s.x-dx,s.y-dy,s.x+dx,s.y+dy)
            if not geom.covers(rect):continue
            xx,yy=coord(s.x,s.y)
            text(xx,yy+size0*.35,num(p),size0,'B',ink,'c');break
def roll_pages(rolls):
    r=rolls['outer']
    page('Рулон    /    01','Лицевая ткань','Сечения на отметках 6 и 12 м служат только для размещения на листе. Разрезать ткань поперёк по этим границам нельзя.','1:21    /    ширина 1500 мм')
    for j,(a,b,title,note) in enumerate([
        (0,6000,'49 деталей','Полоса капюшона 029 идёт целиком. Уложите её по долевой. В PDF 1:1 совместите бумажные листы 29 и 30 до переноса контура.'),
        (6000,12000,'Единое полотно','Читайте ряды сверху вниз. Если номер повторяется на границе рядов, это продолжение одной детали. Полная раскладка дана в outer.dxf.'),
        (12000,r['length_mm'],'17,95 м на раскладку','У каждой кромки оставлено по 15 мм. Между контурами — от 20 мм. Усадка, дефекты ткани и пробные швы в расход не входят.')]):
        y=46+j*78
        roll_pic(r,14,y,21,a,b)
        tag(309,y+5,('%.0f – %.2f м'%(a/1000,b/1000)).replace('.',',') if j==2 else f'{a//1000} – {b//1000} м')
        text(309,y+17,title,4.6,'B',ink)
        para(309,y+26,95,note,3.6)
        arrow(309,y+63,343,green);text(348,y+64,'Долевая',3.2,'B',green)
    page('Рулоны    /    02 – 03','Техническая ткань и подкладка','На широких рулонах расположены 115 тканевых деталей. Отрезки покупной стропы учтены отдельно. Размеры приведены до усадки.','1:15    /    ширина 1500 мм')
    for y,key,name in [(48,'technical','Техническая ткань    /    52 детали    /    5,242 м'),(170,'lining','Подкладка    /    14 деталей    /    2,064 м')]:
        r=rolls[key];tag(14,y-4,name)
        roll_pic(r,14,y,15,0,r['length_mm'])
    arrow(372,98,401,green);text(386,106,'Долевая',3.12,'B',green,'c')
    line(166,165,166,270)
    tag(177,170,'Стропа шириной 25 мм')
    for j,(n,l,ref) in enumerate([(16,90,'Короткие тяги'),(1,485,'086   /   Z05a'),(1,1470,'090   /   Z05b')]):
        yy=186+16*j
        text(177,yy,ref,3.65,'B',ink)
        text(278,yy,f'{n} × {l} мм',3.6,'D',body,'r')
        box(177,yy+3,100*l/1470,2.8,'#BC875D')
    text(177,238,'Итого 3,395 м',5.6,'S',ink)
    para(177,248,103,'Отмеряйте длину на прямой ленте. Метка FIX обозначает закреплённый конец, FREE — свободный.',3.55)
    line(291,165,291,270)
    tag(302,170,'Как переносить')
    para(302,185,100,'Выкладывайте ткань в один слой изнанкой вверх. Сохраняйте направление стрелок. Все парные формы уже развёрнуты нужной стороной.',3.67)
    para(302,217,100,'Номер на плане совпадает с номером детали в ведомости. Для самых узких полос откройте подписанные контуры в technical.dxf или lining.dxf.',3.67)
    text(302,259,'Для реза используйте только CUT.',3.72,'B',red)
def pair_page():
    data=read(P2/'sew_pairs.csv');req(len(data)==61,'seams')
    page('Сборка    /    оболочки','Какие кромки соединить','Одинаковые номера деталей в паре означают две кромки одной полосы. Длины указаны по линии шва. Ориентируйтесь на метки J и SV на лекалах 1:1.','61 шов    /    14 сервисных молний')
    for col in range(2):
        x=14+col*199
        box(x,40,193,10,ink)
        for xx,t in [(3,'Шов'),(27,'Детали'),(66,'Длина, мм'),(105,'Молния'),(138,'От и до, мм')]:text(x+xx,46.6,t,3.22,'B','#ffffff')
        for i,q in enumerate(data[col*31:(col+1)*31]):
            y=50+i*7.25
            if i%2==0:box(x,y,193,7.25,pale)
            a,b=(idx[q[z]] for z in ('a','b'))
            req(abs(float(q['a_mm'])-float(q['b_mm']))<.001,'lengths',q)
            code=q['zipper']
            for xx,t in [(3,q['id']),(27,num(a)+'  /  '+num(b)),(66,fmt(float(q['a_mm']))),(105,code or '—'),(138,(' – '.join(fmt(float(q[z])) for z in ('start_mm','stop_mm'))) if code else '')]:
                text(x+xx,y+4.82,t,3.17,'B' if xx in (3,27) or (xx==105 and code) else 'D',red if code and xx>=105 else ink)
def port_page():
    page('Сборка    /    H02','Где разметить выходы','Шесть меток REF предназначены для сверки. Для пробы используйте отдельный лоскут и мягкие полоски 10 × 1 мм без провода, металла и питания.','1:1 на А3    /    фрагменты кромок')
    for k,y,ref,offset,tip in [(17,46,'J021',0,'От пересечения J019 и J021 двигайтесь по J021 к сгибу основания. Центр каждой метки находится в 15,5 мм от шва.'),
         (1,156,'J001',746,'От пересечения J004 и J001 у головы двигайтесь по J001 к стопам. Центр каждой метки находится в 17 мм от шва.')]:
        p=P[k];x=17
        tag(14,y,num(p)+'    /    '+p['title']+'    /    '+p['id'])
        y+=50
        box(x,y-38,254,50,mix(theme(p),paper,.67))
        line(x,y+12,x+254,y+12,ink,.4)
        line(x,y,x+254,y,ink,.28,(2,1.3))
        for tx,ty,ss in [(x+251,y+8,'Рез'),(x+251,y-3,ref)]:text(tx,ty,ss,3.15,'B',ink,'r')
        if k==17:line(x,y-38,x,y+12,muted,.28,(2,1.3))
        for m in p['ports']:
            u,v=m['center_mm'];w,h=m['size_mm']
            distance=u if k==1 else float(read(P2/'sew_pairs.csv')[20]['a_mm'])-u
            xx=x+distance-offset;yy=y-v
            for d in [-1,1]:
                line(xx+d*w/2,yy-h/2,xx+d*w/2,yy+h/2,'#98235E',.37)
                for z in [-1,1]:line(xx+d*w/2,yy+z*h/2,xx+d*(w/2-2),yy+z*h/2,'#98235E',.37)
            line(xx,yy-1.2,xx,yy+1.2,'#98235E',.28);line(xx-1.2,yy,xx+1.2,yy,'#98235E',.28)
            text(xx,y-29,m['id']+'  REF',3.6,'B','#98235E','c')
            text(xx,y-23,('%.2f'%distance).rstrip('0').rstrip('.').replace('.',',')+' мм',3.3,'D',ink,'c')
        arrow(x,y+20,x+253,green)
        text(x,y+27,f'{offset} мм',3.3,'B',green)
        text(x+253,y+27,f'{offset+254} мм',3.3,'B',green,'r')
        text(x+127,y+27,'Координата от пересечения швов',3.3,'D',green,'c')
        tag(284,y-42,'Как отмерить')
        yy=para(284,y-32,117,tip,3.68)
        para(284,yy+5,117,'Габарит %.0f × %.0f мм. За вычетом 12 мм под припуск номинально остаётся %s мм. Проверьте толщину обтачки и ход бегунка на образце.'%(w,h,fmt(m['reserve_mm'])),3.68)
        if k==17:line(14,141,406,141)
    text(14,266,'Переносите метки мелом. Не прорезайте основной чехол.',5.05,'B',red)
def howto():
    page('Сборка    /    проверка','До первого раскроя','Пробная сборка R10 с метками H02. Наполнение, внутренние мешки, столик и рабочая электроника в комплект лекал не входят.','Пробный макет без питания')
    draw(C,13,297-182,173,136,False)
    tag(14,197,'Контроль перед печатью')
    para(14,207,169,'Для выкроек используйте PDF 1:1. Включите «Фактический размер» и отключите подгонку. Измерьте линейку на каждом листе. Отрезок ниже имеет длину 100 мм при печати атласа на A3 без масштабирования.',3.88)
    line(14,248,114,248,ink,.36)
    for i in range(11):
        line(14+i*10,248,14+i*10,248-(5 if i%5==0 else 2.5),ink,.33)
        if i%5==0:text(14+i*10,255,str(10*i),3.45,'B',ink,'c')
    text(122,249,'мм',3.6,'D',ink)
    line(195,40,195,271)
    y=49
    for j,(t,s) in enumerate([
        ('Проверьте материал','Сначала сшейте пробу из матовой ткани без направленного ворса. Измерьте усадку и толщину сложенного шва. Размеры R10 даны без поправки на растяжение и сжатие наполнителя.'),
        ('Разметьте один слой','Положите лекало надписью вверх, ткань изнанкой вверх. Копируйте каждый номер один раз. Оставьте припуск 12 мм, уже включённый в контур. Перенесите метки швов и креплений мелом.'),
        ('Соберите на намётке','Сначала приметайте крепления. Совместите пары J на листе 17. Втачайте сервисные молнии между точками SV.0 и SV.1. У деталей без молнии оставьте отверстие для вкладыша.'),
        ('Проверьте разъёмы','Разведите тяги правого валика по отдельным рукавам. Проверьте на пустой сборке, что можно снять борт и освободить путь вправо. Убедитесь, что створка открывается влево и край укрытия входит под шаблон столика.'),
        ('Проведите примерку','Сначала используйте манекен и мягкие имитаторы. Для примерки с человеком нужен помощник. Проверьте доступ к застёжкам, швы под нагрузкой и зазоры H02. Нагрев и питание отключены.')]):
        text(206,y,f'0{j+1}',4.25,'B',red)
        text(220,y,t,5,'B',ink)
        last=para(220,y+8,184,s,3.76)
        req(last<y+43,'instructions',j,last)
        y+=45

def overview(rolls):
    page('Итоговая раскладка    /    все материалы','Лежандр. Раскрой по модели','Один слой изнанкой вверх. Припуск ткани 12 мм включён. Стыки рядов на 6 и 12 м не разрезать. Примерка без питания и с помощником.','1:30   на A3    /    133 детали')
    for i,(start,stop,t) in enumerate([(0,6000,'0 – 6 м'),(6000,12000,'6 – 12 м'),(12000,rolls['outer']['length_mm'],'12 – 17,95 м')]):
        y=44+59*i
        tag(14,y-2.6,('Лицевая ткань    /    ' if not i else 'Продолжение    /    ')+t)
        roll_pic(rolls['outer'],14,y,30,start,stop)
    line(222,40,222,212)
    draw(C,226,297-162,177,123,True)
    line(232,169,406,169)
    for j,(v,title) in enumerate([('18','чехлов'),('55','деталей оболочек'),('60','деталей отделки'),('18','отрезков стропы')]):
        x=232+(j%2)*86;y=182+13*(j//2)
        text(x,y,v,6.1,'S',ink);text(x+13,y,title,3.85,'D',body)
    text(232,209,'Ширина ткани 150 см. Размеры без запаса на усадку.',3.9,'B',green)
    for x,key,name in [(14,'technical','Техническая ткань    /    5,242 м'),(199,'lining','Подкладка    /    2,064 м')]:
        tag(x,219.5,name)
        roll_pic(rolls[key],x,222,30,0,rolls[key]['length_mm'])
    tag(282,219.5,'Стропа 25 мм    /    3,395 м')
    x=282
    for l in [1470,485]+[90]*16:
        box(x,227,l/30,25/30,'#B97951')
        line(x,226,x,229,ink,.22)
        x+=l/30
    line(x,226,x,229,ink,.22)
    text(282,237,'1 × 1470 мм   +   1 × 485 мм   +   16 × 90 мм',3.6,'B',ink)
    para(282,251,122,'Номера деталей и линии реза крупнее на листах 15 и 16. Для переноса на ткань используйте отдельные лекала 1:1 или слой CUT в DXF.',3.65)
