"""Layered P3 fabric rolls. All coordinates and text heights are millimetres."""
from collections import Counter
from math import isclose
from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment
from shapely.affinity import affine_transform
from shapely.geometry import Polygon, LineString, Point, box
from shapely.ops import unary_union

LAYERS = {'CUT': 1, 'SEW': 5, 'FOLD': 3, 'GRAIN': 4, 'NOTCH': 2,
          'ATTACHMENT': 6, 'LABEL': 7, 'REF_H02': 30, 'ROLL': 8}


def require(ok, *detail):
    if not ok:
        raise ValueError(detail)


def _middle(poly, avoid, title):
    """Pick an ID box inside the piece, clear of the working lines."""
    space = poly.buffer(-1.5).difference(unary_union(avoid).buffer(.9))
    x0, y0, x1, y1 = poly.bounds
    vertical = (x1-x0 < 100 and y1-y0 > x1-x0)
    if vertical:
        space = affine_transform(space, [0,1,1,0,0,0])
        x0,y0,x1,y1 = y0,x0,y1,x1
    for fs in (7., 5., 3.5, 2.5, 1.8, 1.35):
        width = (1.25*len(title)+2) * fs
        if width > x1-x0:
            continue
        for k in range(41):
            y = (y0+y1)/2 + (-1 if k%2 else 1) * ((k+1)//2)*(y1-y0)/42
            section = space.intersection(LineString([(x0,y),(x1,y)]))
            segments = getattr(section, 'geoms', [section])
            for s in sorted(segments, key=lambda a: -a.length):
                if s.length < width:
                    continue
                a, _, b, _ = s.bounds
                for shift in (.5, .25, .75, .05, .95):
                    l = a+(b-a-width)*shift
                    bounds = (l,y-fs,l+width,y+fs)
                    if space.covers(box(*bounds)):
                        return bounds, fs, vertical
    raise ValueError('No ID space: '+title)


def _label(x, y, text, fs, area, busy):
    """Reserve lettering within the grain-aligned CUT box and avoid duplicate captions."""
    left, bottom, right, top = area
    width, h = len(text)*fs*1.22, fs*.95
    for k in range(30):
        for sx in ((1,-1) if x<(left+right)*.5 else (-1,1)):
            l = min(max(x+2.5 if sx>0 else x-width-2.5, left+1), right-1-width)
            for sy in (1,-1):
                m = y+sy*(3.4+k*(2*h+1))
                rect = l, m-h, l+width, m+h
                if m-h < bottom+.5 or m+h > top-.5 or l < left+.5:
                    continue
                if any(max(l-c,a-l-width,m-h-d,b-m-h)<.45 for a,b,c,d in busy):
                    continue
                busy.append(rect)
                return (l+width/2, m), (min(l+width,max(l,x)),m)
    raise ValueError(('No position for DXF caption',text))


def _add(ms, p, q, check):
    dx, dy = q['translation_mm']
    require(q['rotation_deg']==0,'rotation',p['id'])
    def move(points):
        return [(x+dx,y+dy) for x,y in points]
    def line(layer, points, closed=False):
        ent = ms.add_lwpolyline(points,close=closed,dxfattribs={'layer':layer})
        ent.set_xdata('P3', [(1000,p['id']),(1070,int(p['num']))])
        check.append((layer, closed, points, p['id'], p['num']))
    def caption(layer, text, pos, fs, angle=0):
        ms.add_text(text,dxfattribs={'layer':layer,'height':fs, 'rotation':angle}).set_placement(
            pos,align=TextEntityAlignment.MIDDLE_CENTER)

    cut = move(p['cut_outline_mm'])
    sew = move(p['sew_outline_mm'])
    grain = move(p['grain_mm'])
    line('CUT',cut,True)
    line('SEW',sew,True)
    line('GRAIN',grain)
    reserved = [LineString(grain), Polygon(sew).boundary]
    for v in p['paths']:
        pts = move(v['uv_mm'])
        line(v['layer'],pts)
        reserved.append(LineString(pts))
    marks = []
    for m in p['marks']:
        xy = move([m['uv_mm']])[0]
        reserved.append(Point(xy))
        marks.append((xy,m['layer'],m['label']))
    refs = []
    for port in p.get('ports',[]):
        corners = move(port['rect_mm'])
        require(len(corners)==4 and port.get('reference_only',True),'port',port)
        # Four unconnected L-shaped ticks. Do not draw closed paths on REF_H02.
        for i,(x,y) in enumerate(corners):
            def end(v):
                return (x+.21*(v[0]-x),y+.21*(v[1]-y))
            line('REF_H02',[end(corners[i-1]),(x,y),end(corners[(i+1)%4])])
        ref = Polygon(corners)
        reserved.append(ref)
        refs.append((ref, port['id']+' REF'))

    poly = Polygon(cut)
    title = f"{p['num']:03d} {p['id']}"
    bounds,fs,vertical = _middle(poly,reserved,title)
    a,b,c,d = bounds
    def orient(x,y):
        return (y,x) if vertical else (x,y)
    ms.add_point(orient(a+.5*fs,(b+d)/2),dxfattribs={'layer':'LABEL'})
    caption('LABEL',title,orient((a+c+fs)/2,(b+d)/2),fs,90 if vertical else 0)
    if vertical:
        bounds = b,a,d,c
    busy = [bounds]+[r.bounds for r,_ in refs]+[(x-1,y-1,x+1,y+1) for (x,y),_,_ in marks]
    for ref,text in refs:
        loc, end = _label(*ref.centroid.coords[0],text,2.3,poly.bounds,busy)
        caption('REF_H02',text,loc,2.3)
        ms.add_line(ref.centroid.coords[0], end, dxfattribs={'layer':'REF_H02'})
    for (x,y),layer,text in marks:
        loc, end = _label(x,y,text,1.95,poly.bounds,busy)
        ms.add_circle((x,y),1,dxfattribs={'layer':layer})
        ms.add_line((x,y),end,dxfattribs={'layer':layer})
        caption('LABEL',text,loc,1.95)


def _check(file, check, model):
    loaded = ezdxf.readfile(file)
    require(loaded.units==4 and all(k in loaded.layers for k in LAYERS),'units or layer',file)
    restored = list(loaded.modelspace())
    def stats(items):
        return Counter((e.dxftype(),e.dxf.layer) for e in items)
    require(stats(model)==stats(restored),'entity count',file)
    for original, entity in zip(model,restored,strict=True):
        kind = entity.dxftype()
        if kind=='TEXT':
            require(original.dxf.text==entity.dxf.text,'text')
        attrs = {'LINE':('start','end'),'CIRCLE':('center','radius'),
                 'POINT':('location',),'TEXT':('insert','align_point','height','rotation')}
        for attr in attrs.get(kind,()):
            require(getattr(original.dxf,attr)==getattr(entity.dxf,attr),kind,attr)
    paths = [e for e in restored if e.dxftype()=='LWPOLYLINE']
    for e,(layer,closed,uv,name,num) in zip(paths,check,strict=True):
        require(e.dxf.layer==layer and e.closed==closed,'path type',name,layer)
        require([t.value for t in e.get_xdata('P3')]==[name,num],'ID',name)
        for xy,expected in zip(e.get_points('xy'),uv,strict=True):
            require(all(isclose(v,r,rel_tol=0,abs_tol=1e-7) for v,r in zip(xy,expected)),
                    'path geometry',name,layer)


def export(out, parts, markers):
    """Create one roll per textile. The caller supplies pieces already wrong side up."""
    index = {p['id']:p for p in parts}
    target = Counter((p['id'],n+1) for p in parts for n in range(p['quantity']))
    seen = Counter((r['id'],r['copy']) for m in markers.values() for r in m['placements'])
    require(target==seen and len(index)==len(parts),'roll quantities')
    previous = ezdxf.options.write_fixed_meta_data_for_testing
    try:
        ezdxf.options.write_fixed_meta_data_for_testing = True
        for material, layout in markers.items():
            doc = ezdxf.new('R2010',units=4)
            # Pre-register standard classes, else their DXF order depends on Python hash seed.
            for kind in ('ACDBPLACEHOLDER','LAYOUT'):
                doc.classes.add_class(kind)
            doc.appids.add('P3')
            doc.linetypes.add('P3_SEAM',pattern=[4.8,3,-1.8])
            doc.linetypes.add('P3_FOLD',pattern=[10,7,-1,1,-1])
            for k,color in LAYERS.items():
                style = {'SEW':'P3_SEAM','FOLD':'P3_FOLD'}.get(k,'CONTINUOUS')
                doc.layers.add(k,color=color,linetype=style)
            ms = doc.modelspace()
            w, length, edge = layout['width_mm'], layout['length_mm'], layout['selvedge_mm']
            for y in (0,edge,w-edge,w):
                ms.add_line((0,y),(length,y),dxfattribs={'layer':'ROLL'})
            for x in (0,length):
                ms.add_line((x,0),(x,w),dxfattribs={'layer':'ROLL'})
            ms.add_text(f'P3   {material.upper()}   {length:.3f} x {w} mm    WRONG SIDE UP   CUT LAYER ONLY    REF_H02 = DO NOT CUT',
                        dxfattribs={'height':4,'insert':(edge,w-edge+4),'layer':'ROLL'})
            check = []
            for q in layout['placements']:
                p = index[q['id']]
                require(p['material']==material,'roll material',p['id'])
                _add(ms,p,q,check)
            doc.set_modelspace_vport(height=length*.73,center=(length/2,w/2))
            file = Path(out)/(material+'.dxf')
            doc.saveas(file)
            _check(file,check,ms)
    finally:
        ezdxf.options.write_fixed_meta_data_for_testing = previous
