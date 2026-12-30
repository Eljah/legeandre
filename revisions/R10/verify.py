"""Checks for R10. No live outputs, no human trials. Bodies from published CAD."""
import numpy as np
import json, itertools
from pathlib import Path
from matplotlib.path import Path as Polygon
import model as m
import shell, poses
import cadquery as cq

def volume(a,b):
    cut=a.intersect(b)
    if not cut.isValid():raise ValueError('Invalid boolean')
    return float(sum(e.Volume() for e in cut.Solids())/1000)
def meshes(a):
    return {k:np.array(m.row(k,v,g)['vertices_mm']) for k,(v,g) in a.items()}
def screen(parts):
    # Rigid slide along Y. A separating plane is valid for the continuous convex sweep.
    mesh=meshes(parts)
    panels=shell.plan()
    body=poses.get_poses()
    sweep={n:np.vstack([v,v-[0,m.SLIDE,0]]) for n,v in mesh.items() if parts[n][1] in m.SLED}
    hardware={k:g for k,(s,g) in parts.items() if g in m.SLED or g in ('service','heater')}
    fixed={k:v for k,v in mesh.items() if k not in sweep and parts[k][1] not in ('keyboard','flap','wrap','hood')}
    def compare(u,v):
        tested=[];hits=[]
        for k,a in u.items():
            for n,b in v.items():
                gap=float(poses.separation(a,b))
                if gap<=1e-5:hits.append([k,n])
                tested.append((gap,k,n))
        return dict(count=len(tested),possible_contact=hits,minimum_bound_mm=min(tested))
    def man(p):return {q['id']:np.asarray(q['vertices_mm']) for q in body[p]}
    stationary=compare(sweep,fixed)
    in_motion=compare(sweep,man('ready'))
    # Human vertices inside a swept fabric profile. Intended contact at boundary is excluded.
    seating={}
    for state in body:
        mode='open' if state=='ready' else 'closed' if state=='work' else state
        p,t,hide,_=m.STATES[mode]
        targets={k:mesh[k]-np.array([0,m.SLIDE*t if g in m.SLED else 0,0]) for k,g in hardware.items()}
        rigid=compare(man(state),targets)
        overlaps=[]
        for k,v in man(state).items():
            for obj in panels:
                if obj.group in hide:continue
                axis=obj.axis
                pts=v[(v[:,axis]>obj.start+1.e-5)&(v[:,axis]<obj.end-1.e-5)]
                if len(pts)==0:continue
                profile=np.array(obj.outline)
                orientation=np.sign(np.sum(profile[:,0]*np.roll(profile[:,1],-1)-profile[:,1]*np.roll(profile[:,0],-1)))
                hit=Polygon(profile).contains_points(np.delete(pts,axis,axis=1),radius=-1.e-4*orientation)
                if hit.any():overlaps.append([k,obj.key,int(hit.sum()),pts[hit][0].round(2).tolist()])
        seating[state]=dict(rigid=rigid,soft_vertex_hits=overlaps)
    return dict(slide_static=stationary,slide_withdrawn=in_motion,body=seating)

def solids(parts):
    s={k:shape for k,(shape,g) in parts.items()}
    def pair(a,b):
        x,y=s[a],s[b]
        gap=x.distance(y)
        return dict(a=a,b=b,dist_mm=round(float(gap),6),volume_cm3=round(volume(x,y),7) if gap<1e-5 else 0)
    contacts=[]
    for i in (1,2):
        chain=[f'D10_SKID{i}',f'D10_POST{i}',f'D10_BEAM{i}','T10_TRAY']
        contacts.extend(pair(k,v) for k,v in zip(chain,chain[1:]))
    for pad in [n for n in s if n.startswith('T10_SPACER')]:
        contacts.extend([pair(pad,'T10_TRAY'),pair(pad,'LAPTOP_BASE')])
    # Entire sled moves rigidly, thus volumes & gaps in these pairs are invariant.
    textile=[]
    for q in ('L10_QUILT','S10_SHOULDER','K10_BROW','K10_BRIDGE','K10_L','K10_R'):
        for k in ('T10_TRAY','D10_BEAM1','D10_BEAM2','LAPTOP_BASE','LAPTOP_SCREEN'):
            a,b=s[q].BoundingBox(),s[k].BoundingBox()
            if (max(a.xmin-b.xmax,b.xmin-a.xmax,a.zmin-b.zmax,b.zmin-a.zmax)<24):
                textile.append(pair(q,k))
    mate=[]
    for a,b in [('H10_REAR','H10_ARCH'),('H10_ARCH','B10_RAMP'),('B10_RAMP','B10_LUMBAR'),
                 ('B10_LUMBAR','B10_R'),('B10_LUMBAR','B10_L'),('B10_R','B10_RAMP'),('B10_L','B10_RAMP'),
                 ('L10_QUILT','B10_R'),('L10_QUILT','B10_L'),('S10_SHOULDER','B10_L'),('S10_SHOULDER','B10_R'),
                 ('K10_L','K10_BROW'),('K10_R','K10_BROW'),('K10_BROW','K10_BRIDGE'),('K10_L','K10_BRIDGE'),('K10_R','K10_BRIDGE'),('L10_TOE','L10_QUILT')]:
        mate.append(pair(a,b))
    return dict(load_path=contacts,cloth_equipment=textile,surface_contacts=mate)
def inside_checks(parts):
    """Triangulate the concave *profiles*, then extrude into convex prisms.
    A separated pair of convex hulls excludes crossed edges as well as vertices."""
    import transitions as motion
    from collections import Counter
    checks=Counter()
    prisms={}
    for p in shell.plan():
        w=cq.Wire.makePolygon([cq.Vector(*map(float,v)) for v in p.ring(p.start)],close=True)
        v,f=cq.Face.makeFromWires(w).tessellate(.01)
        q=np.array([x.toTuple() for x in v])[np.array(f)]
        stack=np.concatenate([q,q+np.eye(3)[p.axis]*(p.end-p.start)],axis=1)
        vol=np.linalg.norm(np.cross(q[:,2]-q[:,0],q[:,1]-q[:,0]),axis=1).sum()*.5*(p.end-p.start)
        if abs(vol-parts[p.key][0].Volume())>.1:raise ValueError(p.key)
        prisms[p.key]=stack,stack.min(1),stack.max(1)
    issues=[]
    for mode,rows in poses.get_poses().items():
        hide=m.STATES['closed' if mode=='work' else 'open' if mode=='ready' else mode][2]
        for k,(groups,lo,hi) in prisms.items():
            if parts[k][1] in hide: continue
            for a in rows:
                u=np.array(a['vertices_mm'])
                checks['pairs']+=1
                # Tangency to a support plane is an intended seating boundary.
                if np.any(hi.max(0)<=u.min(0)+1.e-6) or np.any(lo.min(0)>=u.max(0)-1.e-6):continue
                ix=np.where(np.all((hi>u.min(0)+1.e-6)&(lo<u.max(0)-1.e-6),axis=1))[0]
                for i in ix:
                    checks['prism_tests']+=1
                    if not motion.gap(u,groups[i]):
                        issues.append([mode,a['id'],k,int(i)])
                        break
    return dict(**checks,possible_contact=issues)

def flap(parts):
    flap=parts['K10_BRIDGE'][0]
    ss={k:sh for k,(sh,_) in parts.items() if k in ('K10_L','K10_R','K10_BROW','LAPTOP_BASE','LAPTOP_SCREEN','T10_TRAY')}
    trial=[]
    for d in range(0,int(m.ANGLE)+1,3):
        f=m.lift(flap,d)
        b=f.BoundingBox()
        overlaps={n:volume(f,sh) for n,sh in ss.items() if n.startswith('K10_')}
        trial.append(dict(angle_deg=d,low_z_mm=b.zmin,overlap_cm3=overlaps))
    # No other body parts at this height in the X interval of the flap.
    h=max(v[2] for r in poses.get_poses()['work'] if max(p[0] for p in r['vertices_mm'])>=1108 for v in r['vertices_mm'])
    return dict(angle_deg=m.ANGLE,poses=trial,man_max_z_mm=h,lower_bound_mm=min(t['low_z_mm'] for t in trial)-h,
                max_overlap_cm3=max(max(t['overlap_cm3'].values()) for t in trial),scope='Fixed axis, no cloth sag, fingers on the pull or holding force.')

def run(parts):
    res=screen(parts)
    print('Screen',res['slide_static'],res['slide_withdrawn'],flush=True)
    for k,v in res['body'].items():
        print(k,v['rigid']['minimum_bound_mm'],v['rigid']['possible_contact'],v['soft_vertex_hits'],flush=True)
    res['soft_prisms']=inside_checks(parts)
    print('soft',res['soft_prisms'],flush=True)
    res['flap']=flap(parts)
    print('flap',res['flap']['max_overlap_cm3'],res['flap']['lower_bound_mm'],flush=True)
    res.update(solids(parts))
    for k in ('load_path','cloth_equipment','surface_contacts'):
        print(k,[v for v in res[k] if v['volume_cm3']>.0001 or (k!='cloth_equipment' and v['dist_mm']>.0001)],flush=True)
    return res
if __name__=='__main__':
    import sys
    d=run(m.build())
    m.write(Path(sys.argv[1])/'geometry.json',d)
