"""Plotter output and verification for R10 P2."""
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path
import os

import ezdxf
import fitz
import numpy as np
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

MM = 72/25.4
PDF_NAME = 'Lezhandr_R10_P2_1to1.pdf'
COLORS = {'CUT': '#442919', 'SEW': '#987963', 'FOLD': '#598060', 'GRAIN': '#8e4319',
          'ATTACHMENT': '#175a8d', 'NOTCH': '#ad4f16', 'LABEL': '#413124'}
LAYERS = dict(CUT=1, SEW=5, FOLD=3, GRAIN=4, ATTACHMENT=6, NOTCH=2, LABEL=7)
FABRIC = dict(outer='Верх', technical='Техническая ткань', webbing='Стропа',
              lining='Подкладка', insulation='Утеплитель', inner_bag='Внутренний чехол')


def grain(p):
    """Longest horizontal section among the samples, away from curved cutouts."""
    pts = p['sew_outline_mm']
    a, b = pts, np.roll(pts, -1, axis=0)
    best = (-1., None)
    for h in np.linspace(.5, .96, 18):
        for f in (h, 1-h):
            y = pts[:,1].min() + f*np.ptp(pts[:,1])
            mask = (a[:,1] <= y) != (b[:,1] <= y)
            u, v = a[mask], b[mask]
            xx = np.sort(u[:,0]+(y-u[:,1])*(v[:,0]-u[:,0])/(v[:,1]-u[:,1]))
            for x1, x2 in xx.reshape(-1, 2):
                if x2-x1 > best[0]:
                    best = (x2-x1, [(x2+x1)/2, y])
    extent, (x,y) = best
    if any(q['layer']=='FOLD' for q in p['paths']):
        y -= np.ptp(pts[:,1])/4
    half = min(60, extent*.3)
    head = min(3., half*.5)
    return np.array([[x-half, y], [x+half, y], [x+half-head, y+head*.5]])


def annotations(part):
    """Place several IDs at a shared corner on separate leaders."""
    labels = []
    for m in part['marks']:
        x,y = m['uv_mm']
        label = m['label']
        width = max(9, 1.85*len(label))
        pos = None
        for step in range(20):
            for sign in (1,-1):
                y0 = y + sign*(2+step*4) - (2.7 if sign < 0 else 0)
                for x0 in (x+2, x-width-2):
                    if all(x0+width < a or x0 > a+w or abs(y0-b)>3.5 for a,b,w,*_ in labels):
                        pos = x0,y0,width,label,m
                        break
                if pos:
                    break
            if pos:
                break
        if pos is None:
            raise ValueError('Too many labels in ' + part['id'])
        labels.append(pos)
    return labels


def dxf(path, part):
    doc = ezdxf.new('R2010')
    doc.units = 4
    model = doc.modelspace()
    for layer, color in LAYERS.items():
        doc.layers.new(layer, dxfattribs={'color': color})
    for layer, points in [('CUT', part['cut_outline_mm']), ('SEW', part['sew_outline_mm'])]:
        model.add_lwpolyline(points, close=True, dxfattribs={'layer': layer})
    for item in part['paths']:
        model.add_lwpolyline(item['uv_mm'], dxfattribs={'layer':item['layer']})
    model.add_lwpolyline(part['grain_mm'], dxfattribs={'layer':'GRAIN'})
    for x, y, w, text, m in annotations(part):
        model.add_circle(m['uv_mm'], 1, dxfattribs={'layer':m['layer']})
        model.add_text(text, dxfattribs={'height':2.2, 'insert':(x,y), 'layer':'LABEL'})
    lo = part['cut_outline_mm'].min(axis=0)
    model.add_text(f"{part['id']}  x{part['quantity']}  +X  P2", dxfattribs={
        'height':4, 'insert':(lo[0],lo[1]-20), 'layer':'LABEL'})
    doc.saveas(path)
    rd = ezdxf.readfile(path)
    ms = rd.modelspace()
    if rd.units != 4:
        raise ValueError('Wrong DXF units')
    for layer, key in [('CUT','cut_outline_mm'), ('SEW','sew_outline_mm')]:
        entities = ms.query(f'LWPOLYLINE[layer=="{layer}"]')
        if len(entities) != 1 or not entities[0].closed or not np.allclose(
                entities[0].get_points('xy'), part[key], rtol=0, atol=1e-6):
            raise ValueError('Wrong DXF contour ' + part['id'])
    found = [(c.dxf.layer, tuple(c.dxf.center)[:2]) for c in ms.query('CIRCLE')]
    want = [(q['layer'],tuple(q['uv_mm'])) for q in part['marks']]
    if found != want:
        raise ValueError('Wrong DXF markings ' + part['id'])


def path(c, pts, layer, close=False):
    c.setStrokeColor(COLORS[layer])
    c.setLineWidth({'CUT':.34,'SEW':.23}.get(layer, .16))
    c.setDash({'SEW':[3,1.8], 'FOLD':[7,1,1,1]}.get(layer, []))
    line = c.beginPath()
    line.moveTo(*pts[0])
    for xy in pts[1:]:
        line.lineTo(*xy)
    if close:
        line.close()
    c.drawPath(line)
    c.setDash()


def plot_page(c, p, xstart, xend, idx, sections):
    lo, hi = p['cut_outline_mm'].min(axis=0), p['cut_outline_mm'].max(axis=0)
    w = max(210., hi[1]-lo[1]+60.)
    h = max(297., xend-xstart+122.)
    c.setPageSize((w*MM,h*MM))
    c.saveState()
    c.scale(MM,MM)
    c.setFillColor(COLORS['LABEL'])
    c.setFont('P2B',4.6)
    c.drawString(12,h-12,p['id'])
    c.setFont('P2',3.3)
    c.drawRightString(w-12,h-12,f'P2    /    1:1    /    {idx+1} из {sections}')
    fabric = FABRIC.get(p['material'],p['material'])
    c.drawString(12,h-20,f"{fabric}   •   {p['quantity']} шт.   •   припуск {p['seam_allowance_mm']:g} мм   •   габарит кроя {hi[0]-lo[0]:.1f} × {hi[1]-lo[1]:.1f} мм")
    for x, layer, s in [(12,'CUT','Рез'),(36,'SEW','Шов'),(63,'FOLD','Сгиб'),(92,'NOTCH','Метка шва'),
                         (127,'ATTACHMENT','Крепление'),(165,'GRAIN','Долевая')]:
        path(c, [[x,h-27],[x+8,h-27]], layer)
        c.drawString(x+10,h-28,s)
    c.drawString(12,h-35,'Печатать в масштабе 100 %. Обозначения переносить мелом. Кружки не вырезать.')
    if sections > 1:
        c.drawString(12,h-43,'Совместить кресты соседних листов в зоне перекрытия 40 мм. Стык бумаги без шва на ткани.')
    c.setLineWidth(.25)
    c.setStrokeColor(COLORS['CUT'])
    c.line(12,14,112,14)
    for i in range(11):
        c.line(12+10*i,14,12+10*i,18 if i in (0,10) else 16)
    c.drawString(12,21,'100 мм   /   контрольная линейка')
    c.drawRightString(w-12,14,'Пробный пошив без нагрева')
    base, span = 45., xend-xstart
    for b in ([base+20] if idx else []) + ([base+span-20] if idx+1 < sections else []):
        for x in [14,w-14]:
            c.line(x-4,b,x+4,b)
            c.line(x,b-4,x,b+4)
    c.saveState()
    region = c.beginPath()
    y0 = base if idx else base-24
    y1 = base+span if idx+1<sections else base+span+24
    region.rect(0,y0,w,y1-y0)
    c.clipPath(region, stroke=0)
    c.translate((w+hi[1]+lo[1])/2, base-xstart)
    c.rotate(90)
    for layer,key in [('CUT','cut_outline_mm'),('SEW','sew_outline_mm')]:
        path(c, p[key],layer,True)
    for q in p['paths']:
        path(c, q['uv_mm'], q['layer'])
    path(c, p['grain_mm'], 'GRAIN')
    for x,y,width,text,m in annotations(p):
        point = m['uv_mm']
        color = COLORS[m['layer']]
        c.setFillColor(color)
        c.setStrokeColor(color)
        c.setLineWidth(.18)
        c.circle(*point, 1.)
        c.line(*point, x+width if x<point[0] else x, y+1)
        c.setFont('P2',2.5)
        c.drawString(x,y,text)
    c.restoreState()
    c.restoreState()
    c.showPage()
    return w,h


def export(book, root):
    directory = root / 'dxf'
    directory.mkdir(parents=True, exist_ok=True)
    fonts = Path(os.environ.get('R10_FONT_DIR', '/usr/share/fonts/truetype/dejavu'))
    for name, suffix in [('P2',''),('P2B','-Bold')]:
        pdfmetrics.registerFont(TTFont(name, str(fonts / ('DejaVuSans'+suffix+'.ttf'))))
    plot = Canvas(str(root/PDF_NAME), invariant=1)
    plot.setTitle('Лежандр R10   /   Проверочный раскрой P2   /   1:1')
    pages = []
    for part in book.parts.values():
        part['grain_mm'] = grain(part)
        dxf(directory/(part['id']+'.dxf'), part)
        x = part['cut_outline_mm'][:,0]
        n = ceil(np.ptp(x)/4000)
        partition = np.linspace(x.min(), x.max(), n+1)
        for i in range(n):
            a, b = partition[i]-(20 if i else 0), partition[i+1]+(20 if i<n-1 else 0)
            w,h = plot_page(plot, part, a, b, i, n)
            pages.append(dict(page=len(pages)+1, panel=part['id'], width_mm=w, height_mm=h,
                              x_range_mm=[a,b], section=i+1, sections=n))
    plot.save()
    with fitz.open(root/PDF_NAME) as doc:
        if len(doc) != len(pages):
            raise ValueError('Wrong page count')
        for q, page in zip(pages, doc):
            if not np.allclose([page.rect.width/MM,page.rect.height/MM],
                               [q['width_mm'],q['height_mm']], rtol=0, atol=.01):
                raise ValueError('Unexpected PDF dimensions')
            if q['panel'] not in page.get_text():
                raise ValueError('Missing title ' + q['panel'])
            if not any(item[0]=='l' and abs((item[2]-item[1]).x/MM-100) < .01
                       for drawing in page.get_drawings() for item in drawing['items']):
                raise ValueError('Missing 100 mm ruler')
    return pages


def nest(parts, out):
    """Conservative shelf nesting. The separation test uses bounding rectangles."""
    rolls = defaultdict(list)
    for item in parts.values():
        for n in range(item['quantity']):
            rolls[item['material']].append((item,n+1))
    markers = {}
    for material, group in rolls.items():
        group.sort(key=lambda r: -np.ptp(r[0]['cut_outline_mm'][:,0]))
        placements, occupied = [], []
        x = y = 15.
        span = 0.
        doc = ezdxf.new('R2010')
        doc.units = 4
        ms = doc.modelspace()
        for item,n in group:
            uv = item['cut_outline_mm']
            L, W = np.ptp(uv,axis=0)
            if y+W > 1485+1e-6:
                x += span + 20
                span = 0.
                y = 15.
            delta = [x,y]-uv.min(axis=0)
            shape = uv + delta
            lo, hi = shape.min(axis=0), shape.max(axis=0)
            if (lo < 15-1e-6).any() or hi[1] > 1485+1e-6:
                raise ValueError('Roll edge crossing')
            for a, b in occupied:
                if np.maximum(a-hi, lo-b).max() < 20-1e-6:
                    raise ValueError('Roll spacing')
            occupied.append((lo,hi))
            placements.append(dict(id=item['id'], copy=n, translation_mm=delta, rotation_deg=0))
            ms.add_lwpolyline(shape, close=True)
            ms.add_text(item['id'], dxfattribs={'height':4,'insert':(x,y-6)})
            y += W + 20
            span = max(span,L)
        doc.saveas(out/(material+'_1500mm.dxf'))
        markers[material] = dict(width_mm=1500, length_mm=x+span+15, selvedge_mm=15, gap_mm=20,
                                 placements=placements)
    if Counter(q['id'] for roll in markers.values() for q in roll['placements']) != Counter({
            p['id']: p['quantity'] for p in parts.values()}):
        raise ValueError('Incorrect quantities')
    return markers
