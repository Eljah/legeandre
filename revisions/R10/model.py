"""R10 physical assembly and exchange formats, millimetres. No robot or heating outputs."""
import sys, os, json, math, itertools
from pathlib import Path
import numpy as np
import cadquery as cq
import shell,poses
from scipy.spatial.transform import Rotation
HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'R08'
SLIDE=820.
TILT=16
COL={'base':'A18168','sole':'614B3B','back':'B59778','mat':'967660','roll_L':'B79878','roll_R':'B79878',
     'hood':'8D6B50','wrap':'A78565','quilt':'9A795C','toe':'9A795C','keyboard':'C2A587','flap':'CEB498',
     'desk':'635851','column':'594C44','pad':'342E27','laptop':'383734','keys':'5B5A55','human':'B9C6BB',
     'screen':'344E50','heater':'B05130','power':'925A32','signal':'456D66','interlock':'996D2B','service':'554C45'}
SLED={'column','pad','desk','laptop','screen','keys'}
HIDE={'service','power','signal','interlock','heater'}
# Fabric modules and the optional mat can be detached. Disassembled modules
# are listed in the manifest. This is not a dynamic cloth generator.
STATES={
 'core':('work',0,{'mat','quilt','toe','wrap','keyboard','hood'}|SLED,False),
 'sit':('work',0,{'mat','quilt','toe','wrap','keyboard','hood'}|SLED,True),
 'closed':('work',0,{'mat'},True),
 'work':('work',0,{'mat'},True),
 'release_hands':('ready',0,{'wrap','keyboard','mat'},True),
 'park':('ready',1,{'wrap','keyboard','mat','hood'},True),
 'open':('ready',1,{'wrap','keyboard','hood','roll_R','quilt','toe'},True)}
for k in poses.CONFIGS:
    if k not in ('work','ready'):
        STATES[k]=(k,1,STATES['open'][2],True)
for _,_,hidden,_ in STATES.values():
    if 'keyboard' in hidden:hidden.add('flap')
ANGLE=108.
def lift(s,degrees):
    return s.rotate((1108,-268,649),(1300,-268,649),float(degrees))
def write(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False,default=lambda v:v.tolist())+'\n',encoding='utf-8')
def box(a,b):
    return cq.Solid.makeBox(*map(float,np.subtract(b,a)),cq.Vector(*map(float,a)))
def sweep(r,d):
    w=cq.Wire.makePolygon([cq.Vector(*map(float,p)) for p in r],close=True)
    return cq.Solid.extrudeLinear(w,[],cq.Vector(*map(float,d)))
def slide(sh,t):return sh.translate((0,-SLIDE*t,0)) if t else sh
def build():
    parts={}
    def add(k,s,g):
        if not s.isValid() or s.Volume()<=0:raise ValueError(k)
        parts[k]=(s,g)
    for p in shell.plan():add(p.key,sweep(p.ring(p.start),np.eye(3)[p.axis]*(p.end-p.start)),p.group)
    orig=cq.Assembly.load(str(OLD/'cad/Lezhandr_R08_interior.step'))
    for k,o in orig.objects.items():
        if k.startswith(('EH08_','LAPTOP_','KEY_')):
            add(k,o.obj.located(o.loc),'heater' if k.startswith('EH08_') else 'keys' if k.startswith('KEY_')
                else 'screen' if 'SCREEN' in k else 'laptop')
    # Plate and feet are constructed in the very same local plane as the notebook bottom.
    def tilt(s):return s.rotate((0,0,0),(0,1,0),-TILT)
    inv=parts['LAPTOP_BASE'][0].rotate((0,0,0),(0,1,0),TILT)
    bottom=inv.BoundingBox().zmin
    po=bottom-18
    plate=box((1125,-340,po),(1515,340,po+2))
    perforations=[cq.Solid.makeCylinder(10.,4.,cq.Vector(x,y,po-1)) for y in range(-120,121,40)
                  for x in (1275,1315,1355)]
    plate=plate.cut(*perforations)
    add('T10_TRAY',tilt(plate),'desk')
    for i,x in enumerate([1219,1406]):
        for sy in (-1,1):
            add('T10_SPACER_%s_%s'%(i,sy),tilt(box((x-12,sy*177-9,po+2),(x+12,sy*177+9,bottom))),'pad')
    # Feet pass through two open tunnels between the sole inserts. Runners stay below the deck.
    s,c=np.sin(np.deg2rad(TILT)),np.cos(np.deg2rad(TILT))
    for i,x in enumerate([1160,1340],1):
        top=lambda u:po/c+u*s/c
        x0=x-16;x1=x+16
        def rail(a,b,lower):
            return sweep([(u,a,z) for u,z in ((x0,lower(x0)),(x1,lower(x1)),(x1,top(x1)),(x0,top(x0)))],(0,b-a,0))
        add(f'D10_BEAM{i}',rail(-449,319,lambda u:top(u)-30),'column')
        add(f'D10_POST{i}',rail(-495,-449,lambda u:32),'column')
        add(f'D10_SKID{i}',box((x-37,-510,0),(x+37,325,32)),'column')
    # Locks, release and cables require physical qualification. No mains equipment inside the upholstery.
    add('J10_EXTERNAL',box((640,-593,73),(800,-505,161)),'service')
    return parts

def row(k,s,g):
    v,f=s.tessellate(.4,.20)
    return dict(id=k,group=g,vertices_mm=[list(q.toTuple()) for q in v],faces=f)
def scene(parts,mode):
    pose,t,omit,occupied=STATES[mode]
    return {k:(slide(s,t) if g in SLED else lift(s,ANGLE) if mode=='work' and g=='flap' else s,g) for k,(s,g) in parts.items() if g not in omit}

def export(parts,out):
    out.mkdir(exist_ok=True,parents=True)
    reports=[]
    for name in ['core','closed','work','open']:
        a=cq.Assembly(name='R10_'+name)
        ss=scene(parts,name)
        for k,(s,g) in ss.items():
            color=tuple(int(COL[g][j:j+2],16)/255 for j in [0,2,4])
            a.add(s,name=k,color=cq.Color(*color))
        f=out/f'Lezhandr_R10_{name}.step'
        a.export(str(f))
        read=cq.importers.importStep(str(f)).val()
        expected=sum(len(sh.Solids()) for sh,_ in ss.values())
        if not read.isValid() or len(read.Solids())!=expected:raise ValueError(f)
        reports.append(dict(file=f.name,solids=expected,valid=True,person_in_STEP=False,
                            components=sorted(ss),detached_or_omitted=sorted(set(parts)-set(ss))))
    write(out/'exports.json',reports)

def assembly_data(parts):
    return dict(parts=[row(k,s,g) for k,(s,g) in parts.items()],
                poses=poses.get_poses(),flap_up=row('K10_BRIDGE_OPEN',lift(parts['K10_BRIDGE'][0],ANGLE),'flap'),colors=COL,travel_mm=SLIDE,moving=sorted(SLED),
                states={k:dict(pose=p,slide=f,omit=sorted(m),occupied=h) for k,(p,f,m,h) in STATES.items()})
if __name__=='__main__':
    out=Path(sys.argv[1]);out.mkdir(exist_ok=True,parents=True)
    parts=build()
    (out/'meshes.json').write_text(json.dumps(assembly_data(parts),separators=(',',':')))
    print('Meshes built',flush=True)
    export(parts,out/'cad')
