"""R10 solid/cover audit in mm. No applied force, tissue model, or powered outputs."""
from pathlib import Path
import sys, csv, json
import numpy as np
import cadquery as cq
ROOT=Path(__file__).resolve().parents[3]/'revisions/R10'
sys.path.insert(0,str(ROOT))
import poses

def read(file):
    return json.loads((ROOT/file).read_text(encoding='utf-8'))

def support(u,lo,hi):
    """Bound distance from a mesh to a sharp box by supporting plane / vertex witness.
    Convex combination of body vertices is used ONLY to generate trial normals.
    No assumption of convexity is needed for the support lower bound."""
    clipped=u.clip(lo,hi)
    delta=u-clipped
    i=np.argmin(np.sum(delta**2,axis=1)); p=delta[i]
    lower=0.
    for _ in range(512):
        n=p/np.linalg.norm(p)
        w=u[(u@n).argmin()]-np.where(n>0,hi,lo)
        lower=max(lower,float(w@n))
        d=w-p
        if np.linalg.norm(p)-lower<1e-6 or d@d<1e-18:break
        p=p+np.clip(-(p@d)/(d@d),0.,1.)*d
    return lower,i

def ray_map(items,frame,s,t):
    # Distances from top plane along local +normal. Keep closest projected surface.
    h=np.full((len(s),len(t)),np.inf)
    for r in items:
        p=np.asarray(r['vertices_mm'])@frame.T
        if p[:,0].max()<s[0] or p[:,0].min()>s[-1] or p[:,1].max()<t[0] or p[:,1].min()>t[-1]:continue
        for tri in p[np.asarray(r['faces'])]:
            lo=tri.min(0); hi=tri.max(0)
            i,j=np.searchsorted(s,[lo[0]-1.e-7,hi[0]+1.e-7])
            k,l=np.searchsorted(t,[lo[1]-1.e-7,hi[1]+1.e-7])
            if i>=j or k>=l:continue
            a,b,c=tri;b=b-a;c=c-a
            den=b[0]*c[1]-c[0]*b[1]
            if abs(den)<1.e-12:continue
            x=s[i:j,None]-a[0];y=t[None,k:l]-a[1]
            w=(x*c[1]-y*c[0])/den;v=(b[0]*y-b[1]*x)/den
            z=a[2]+w*b[2]+v*c[2]
            block=h[i:j,k:l]
            np.minimum(block,z,out=block,where=(w>=-1.e-7)&(v>=-1.e-7)&(w+v<=1+1.e-7))
    return h

def seams():
    panels={p['id']:p for p in read('generated/P2/pieces.json')}
    for j in read('generated/P2/seams.json'):
        if j['parent'] not in ['B10_RAMP','B10_LUMBAR','F10_DECK']: continue
        for seg in j['segments']:
            name,i=seg['a']
            outline=np.array(panels[name]['xyz_border_mm'])
            a,b=outline[i],outline[(i+1)%len(outline)]
            if j.get('zipper'):
                if len(j['segments'])!=1 or abs(j['closed_ends_mm'][0]-j['closed_ends_mm'][1])>1e-6:
                    raise ValueError('Check service zipper orientation')
                v=(b-a)/np.linalg.norm(b-a)
                a=a+v*j['closed_ends_mm'][0];b=b-v*j['closed_ends_mm'][1]
            yield j.get('zipper',j['id']),a,b

def run(out):
    out.mkdir(exist_ok=True,parents=True)
    mod=cq.Assembly.load(str(ROOT/'generated/cad/Lezhandr_R10_core.step'))
    shapes={k:v.obj.located(v.loc) for k,v in mod.objects.items() if v.obj}
    d=read('control/design.json'); persons=poses.get_poses()
    if len(persons)!=10: raise ValueError('Expected 10 body poses')
    result={}; rows=[]; margin=1000*d['thermal']['unheated_strip_m']
    for zone,data in d['channels'].items():
        seat=zone=='seat'
        # Direction of the upper plane from the large planar faces of the actual STEP.
        solid=shapes[data['envelope']]
        top=max((f for f in solid.Faces() if f.normalAt().z>0),key=lambda f:f.Area())
        n=np.array(top.normalAt().toTuple());u=np.cross([0,1,0],n)
        frame=np.array([u,[0,1,0],n])
        if not np.allclose(frame@frame.T,np.eye(3),atol=1.e-7):raise ValueError(zone)
        vertices=np.array([v.Center().toTuple() for v in solid.Vertices()])@frame.T
        lo,hi=vertices.min(0),vertices.max(0)
        if not np.allclose(hi-lo,[1000*data['L_m'],1000*data['W_m'],5],atol=1.e-5):raise ValueError(zone)
        host=['F10_DECK'] if seat else ['B10_RAMP','B10_LUMBAR']
        overlaps={k:float(shapes[k].intersect(solid).Volume()/1e3) for k in host}
        if abs(sum(overlaps.values())-solid.Volume()/1e3)>.01: raise ValueError('Exposed cassette')
        distances={}
        for name,a,b in seams():
            dist=solid.distance(cq.Edge.makeLine(cq.Vector(*a),cq.Vector(*b)))
            if name.startswith('SV') or dist<30:
                if name not in distances or distances[name]['gap_mm']>dist:
                    distances[name]=dict(gap_mm=float(dist),a_mm=a.tolist(),b_mm=b.tolist())
        # CAD exposed faces of the deck / inclined cushion, restricted to the active patch.
        line=[]
        for k in host+(['B10_LUMBAR'] if seat else []):
            for f in shapes[k].Faces():
                direction=np.array(f.normalAt().toTuple())
                if direction@n<.01 or (not seat and direction@n<.9999):continue
                p=np.array([v.Center().toTuple() for v in f.Vertices()])@frame.T
                if p[:,1].min()>lo[1]+margin or p[:,1].max()<hi[1]-margin:continue
                x,y=p[p[:,0].argmin()],p[p[:,0].argmax()]
                if x[0]<hi[0]-margin and y[0]>lo[0]+margin: line.append((k,x,y))
        offset=[]
        for name,a,b in line:
            lim=[max(a[0],lo[0]+margin),min(b[0],hi[0]-margin)]
            if name=='F10_DECK':
                lim[0]=max(q[2][0] for q in line if q[0]=='B10_LUMBAR')
            vals=np.interp(lim,[a[0],b[0]],[a[2],b[2]])-hi[2]
            if vals.min()<=0:raise ValueError('Cover depth')
            offset.append(dict(host=name,along_mm=(np.asarray(lim)-lo[0]).tolist(),cover_mm=vals.tolist()))
        offset.sort(key=lambda q:q['along_mm'][0])
        if len(offset)!=2 or abs(offset[0]['along_mm'][1]-offset[1]['along_mm'][0])>.001:
            raise ValueError('Non-contiguous active cover')
        info=result[zone]=dict(envelope_mm=(hi-lo).tolist(),step_volume_cm3=solid.Volume()/1000,
             overlap_cm3=overlaps,normal_xyz=n.tolist(),active_cover_segments=offset,seams=distances,
             gap_bounds_mm={},pose_area_cm2={})
        # Project the service line onto the area with a nominal unheated 20-mm border.
        tag='SV004' if seat else 'SV003'
        proj=np.asarray([distances[tag]['a_mm'],distances[tag]['b_mm']])@frame.T-lo
        W=hi-lo
        along=proj[0,0]
        span=min(proj[:,1].max(),W[1]-margin)-max(proj[:,1].min(),margin)
        if abs(proj[1,0]-along)>1.e-4 or span<=0 or not margin<along<W[0]-margin:
            raise ValueError('Service footprint changed, review the fixture')
        info['service_over_active']=dict(zipper=tag,distance_from_head_edge_mm=float(along),width_mm=float(span))
        if seat:
            info['active_under_wedge_cm2']=float((along-margin)*(W[1]-2*margin)/100)
            info['active_under_wedge_fraction']=float((along-margin)/(W[0]-2*margin))
        for mode,items in persons.items():
            # Sharp box circumscribes the actual 1 mm rounded STEP. An actual vertex-to-solid
            # distance is an upper bound on distance to the triangulated body.
            bounds=[]
            candidates=[]
            for r in items:
                p=np.array(r['vertices_mm'])
                q=p@frame.T
                bound=np.linalg.norm(np.maximum(0.,np.maximum(lo-q.max(0),q.min(0)-hi)))
                candidates.append((bound,r['id'],p,q))
            best=float('inf')
            for bound,part,p,q in sorted(candidates,key=lambda z:z[0]):
                if bound>best:break
                lower,i=support(q,lo,hi)
                upper=solid.distance(cq.Vertex.makeVertex(*p[i]))
                bounds.append((lower,upper,part))
                best=min(best,upper)
            lower=min(q[0] for q in bounds);_,upper,key=min(bounds,key=lambda q:q[1])
            if lower<1.e-5 or lower>upper+1.e-4:raise ValueError((zone,mode,lower,upper))
            info['gap_bounds_mm'][mode]=dict(lower=lower,upper=upper,witness=key)
            for step in [5.,2.5]:
                s,t=[np.arange(a+margin+step/2,b-margin,step) for a,b in zip(lo[:2],hi[:2])]
                base=np.full_like(s,-np.inf)
                for name,a,b in line:
                    vals=np.interp(s,[a[0],b[0]],[a[2],b[2]],left=-np.inf,right=-np.inf)
                    base=np.maximum(base,vals)
                if not np.isfinite(base).all():raise ValueError('Uncovered panel')
                air=ray_map(items,frame,s,t)-base[:,None]
                if air.min() < -.001:raise ValueError(('Body enters support',mode,zone,float(air.min())))
                areas=[round(float((air<=gap).sum()*step**2/100),4) for gap in [2,5,10,20]]
                rows.append([zone,mode,step,*areas])
                if step==2.5:info['pose_area_cm2'][mode]=areas
    with (out/'coverage.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['zone','pose','pitch_mm','within_2mm_cm2','within_5mm_cm2','within_10mm_cm2','within_20mm_cm2']);w.writerows(rows)
    result['scope']='Unloaded CAD. Gap bounds to STEP and virtual manikin mesh. Active area projection to the outer support profile at 2/5/10/20 mm thresholds, not contact pressure or skin temperature. No cutouts or hardware thickness included.'
    (out/'results.json').write_text(json.dumps(result,allow_nan=False,indent=2)+'\n')
    return result
if __name__=='__main__':run(Path(sys.argv[1]))
