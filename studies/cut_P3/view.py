"""Hidden-surface axonometry from R10 panel boundaries. No exterior images."""
from functools import lru_cache
import numpy as np
from shapely.geometry import Polygon
from shapely import STRtree,unary_union
from kit import load,GEN
import math
from reportlab.lib.colors import HexColor
colors={'F':'#C6AB87','B':'#D18D66','E':'#B3AF90','S':'#CFAB78','K':'#A97558','H':'#829F94','L':'#DCB97C'}
def rgb(c):return [int(c[i:i+2],16) for i in [1,3,5]]
def shade(c,k):return '#'+''.join('%02x'%round(min(255,max(0,t*k))) for t in rgb(c))
def mix(c,d,k):return '#'+''.join('%02x'%round(x*(1-k)+y*k) for x,y in zip(rgb(c),rgb(d)))
def norm(v):return v/np.linalg.norm(v)
def each(geom):
    if geom.is_empty:return
    if geom.geom_type=='Polygon':yield geom
    elif hasattr(geom,'geoms'):
        for sub in geom.geoms:yield from each(sub)
@lru_cache(maxsize=8)
def model(exploded,focus):
    look=norm(np.array([.98,-1.32,.78]))
    right=norm(np.cross([0,0,1],look))
    up=np.cross(look,right)
    rot=np.array([right,up,look]).T
    light=norm(np.array([.1,-.48,1.]))
    objects=[]
    for p in load(GEN/'panels.json')['panels']:
        parent=p['parent']
        if focus and parent not in focus:continue
        if not focus and not exploded and parent=='E10_MAT':continue
        add=np.zeros(3)
        if exploded:
            add={'F':[0,0,-160],'H':[-85,0,285],'L':[190,0,365],'B':[0,0,0],'E':[10,185,-100],'K':[95,0,520],'S':[0,0,480]}[parent[0]]
            if parent=='B10_L':add=[0,-145,0]
            if parent=='B10_R':add=[0,145,0]
            if parent=='H10_REAR':add=[-260,0,285]
            if parent=='L10_TOE':add=[330,0,365]
            if parent.startswith('F10_FOOT'):add=[0,0,-255]
        faces=[]
        if 'grid_mm' in p:
            a=np.array(p['grid_mm']);faces=[np.array([a[0,i],a[0,i+1],a[1,i+1],a[1,i]]) for i in range(a.shape[1]-1)]
        else:faces=[np.array(p['xyz_border_mm'])]
        for xyz in faces:
            screen=(xyz+add)@rot
            poly=Polygon(screen[:,:2]).buffer(0)
            if poly.area<1.e-4:continue
            A=np.column_stack([screen[:,:2],np.ones(len(screen))])
            depth=np.linalg.lstsq(A,screen[:,2],rcond=None)[0]
            normal=norm(rot@np.array([-depth[0],-depth[1],1]))
            bright=.87+.22*np.dot(normal,light)+.05*normal[2]
            if 'grid_mm' not in p:bright-=.07
            objects.append((poly,parent,depth,shade(colors[parent[0]],bright)))
    tree=STRtree([o[0] for o in objects])
    surface=[]
    for i,(poly,parent,depth,color) in enumerate(objects):
        mask=[]
        for j in sorted(tree.query(poly)):
            if i==j:continue
            other=objects[j];diff=other[2]-depth
            common=poly.intersection(other[0])
            for patch in each(common):
                if patch.area<1.e-6:continue
                pt=patch.representative_point()
                val=diff@[pt.x,pt.y,1]
                if val>1.e-6 or (abs(val)<1e-6 and j>i):mask.append(patch)
        for q in each(poly.difference(unary_union(mask))):
            if q.area>1.e-4:surface.append((q,parent,color))
    return surface,unary_union([q for q,_,_ in surface]).bounds
def draw(c,x,y,w,h,exploded=False,focus=()):
    """Use physical millimetres. Canvas origin bottom-left, y up."""
    surf,(xa,ya,xb,yb)=model(exploded,tuple(focus))
    z=min(w/(xb-xa),h/(yb-ya))
    def shape(q):
        line=c.beginPath()
        for ring in [q.exterior,*q.interiors]:
            for i,(u,v) in enumerate(ring.coords):
                (line.moveTo if not i else line.lineTo)(x+w/2+z*(u-(xa+xb)/2),y+h/2+z*(v-(ya+yb)/2))
            line.close()
        return line
    c.saveState(); c.setLineJoin(1);c.setLineCap(1)
    for q,_,color in surf:
        c.setFillColor(HexColor(color));c.setStrokeColor(HexColor(color));c.setLineWidth(.09)
        c.drawPath(shape(q),stroke=1,fill=1,fillMode=0)
    c.setStrokeColor(HexColor('#56483B'));c.setLineWidth(.19)
    for o in sorted({s[1] for s in surf}):
        polys=unary_union([s[0] for s in surf if s[1]==o],grid_size=.002)
        for q in each(polys.buffer(.08).buffer(-.08).simplify(.1)):
            if q.area>3:c.drawPath(shape(q),stroke=1,fill=0)
    c.restoreState()
if __name__=='__main__':
    from reportlab.pdfgen.canvas import Canvas
    c=Canvas('/tmp/m.pdf',pagesize=(1000,570))
    draw(c,20,70,455,440);draw(c,510,18,460,530,True);c.save()
