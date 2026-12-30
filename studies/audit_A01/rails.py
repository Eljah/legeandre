"""Compare *exported* longitudinal B-splines at equal X; no sewing tension model."""
import json
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree
from step_check import load

def rail(shape,x0,x1,y0,sy):
    edges=[e for e in shape.Edges() if np.linalg.norm(np.array(e.startPoint().toTuple()[:2])-[x0,sy*y0])<1e-4 and abs(e.startPoint().z-(570 if x0==965 else 60))<1e-5 and abs(e.endPoint().x-x1)<1e-4]
    assert len(edges)==1
    c=edges[0]._geomAdaptor()
    a=np.array([c.Value(float(t)).Coord() for t in np.linspace(c.FirstParameter(),c.LastParameter(),10001)])
    if not np.all(np.diff(a[:,0])>0):raise ValueError('Non-monotonic edge')
    return PchipInterpolator(a[:,0],a[:,1:])

def evaluate(f,g,start,end):
    xs=np.linspace(start,end,round(end-start)+1)
    dyz=f(xs)-g(xs)
    dist=np.linalg.norm(dyz,axis=1)
    k=int(np.argmax(dist))
    def length(fn):
        return np.linalg.norm(np.diff(np.c_[xs,fn(xs)],axis=0),axis=1).sum()
    # Independent nearest-point screen at 0.05 mm longitudinal sampling of the two rails.
    # Sampling provides an estimate of symmetric Hausdorff distance, not a certified bound.
    xx=np.linspace(start,end,round(end-start)*20+1)
    a=np.c_[xx,f(xx)]
    b=np.c_[xx,g(xx)]
    near=max(cKDTree(a).query(b)[0].max(),cKDTree(b).query(a)[0].max())
    return dict(max_nearest_sample_mm=near,x_range=[start,end],max_same_x_mm=dist[k],at_x_mm=xs[k],
                delta_yz_mm=dyz[k].tolist(),first_length_mm=length(f),second_length_mm=length(g))
def run():
    shapes=load('open')
    z01=json.loads((Path(__file__).resolve().parents[2]/'revisions/R08/harness/zippers.json').read_text())[0]
    z=np.asarray(z01['points_mm'])
    out={'scope':'Positions of specified CAD edges at common X at 1 mm intervals. Also estimated symmetric nearest-sample deviation every 0.05 mm. Neither metric measures physical openings. No allowance for guards, tapes or deformation.'}
    for sy in (1,-1):
        lower=rail(shapes['O08_SMOOTH_LOWER'],55,2345,70,sy)
        canopy=rail(shapes['H08_CANOPY'],55,820,70,sy)
        quilt=rail(shapes['L08_CONTINUOUS_COVER'],965,2320,522,sy)
        out['hood_vs_lower_'+str(sy)]=evaluate(canopy,lower,55,820)
        out['quilt_vs_lower_'+str(sy)]=evaluate(quilt,lower,965,2230)
        if sy==1:
            out['z01_vs_quilt']=evaluate(PchipInterpolator(z[:,0],z[:,1:]),quilt,965,2230)
    return out
if __name__=='__main__':print(json.dumps(run(),indent=2,allow_nan=False))
