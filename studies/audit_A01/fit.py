"""Diagnostic cuts of model_R08 + one design hypothesis. All lengths in mm."""
import json, sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
import vtk
sys.dont_write_bytecode=True
from exit_check import model, vert

M=model.BYID
def horizontal(row,x,z):
    """All y crossings on a ray through (x,z), triangulated CAD surfaces."""
    if not row["faces"]:return []
    v=vert(row)
    if x<v[:,0].min() or x>v[:,0].max() or z<v[:,2].min() or z>v[:,2].max():return []
    a,b,c=v[np.asarray(row['faces'])].transpose(1,0,2)
    u,v,d=b-a,c-a,[x,0,z]-a
    def cross(p,q):return p[:,0]*q[:,2]-p[:,2]*q[:,0]
    det=cross(u,v)
    with np.errstate(invalid='ignore',divide='ignore'):
        s,t=cross(d,v)/det,cross(u,d)/det
        y=(a[:,1]+s*u[:,1]+t*v[:,1])[(abs(det)>1e-8)&(s>=-1e-8)&(t>=-1e-8)&(s+t<=1+1e-8)]
    return np.unique(y.round(5)).tolist()

def cuts():
    result=[]
    for x in [1050,1110,1250,1400]:
        z=230
        hits={k:a for k,r in M.items() if 'open' in r['states'] and (a:=horizontal(r,x,z))}
        wall=hits['O08_SMOOTH_LOWER']
        assert len(wall)==4
        ys=max(y for k in hits if k.startswith('M_') for y in hits[k])
        result.append(dict(x=x,z=z,y_intercepts=hits,shell_width_y=wall[-1]-wall[-2],
                           body_to_shell_y=wall[-2]-ys))
    return result

def head():
    # Yaw about a vertical axis through the centre of the head. This manikin has no nose, hair, etc.
    v=vert(M['M_HEAD']);ctr=(v.min(0)+v.max(0))/2
    tgts=['H08_CANOPY','S08_WRAP_1','S08_WRAP_-1','H08_REMOVABLE_NAPE_PILLOW']
    ds={}
    for k in tgts:
        f=vtk.vtkImplicitPolyDataDistance()
        f.SetInput(model.poly(vert(M[k]),M[k]['faces']))
        ds[k]=f
    rows=[]
    for angle in range(-90,91,15):
        pts=Rotation.from_euler('z',angle,degrees=True).apply(v-ctr)+ctr
        rows.append(dict(angle=angle,distances={k:round(min(abs(f.EvaluateFunction(p)) for p in pts),3)
                                                for k,f in ds.items()}))
    return dict(scope="Sampled head vertices to mesh, yaw at fixed head centre. No anatomy or textile movement.",
                measurements=rows)

def tray():
    slope=np.tan(np.deg2rad(16))
    def b(key):
        v=vert(M[key])
        return v[:,2]-v[:,0]*slope
    low=b('T07_AL_PERFORATED_TRAY').min()
    c=max(b('D_C1_CANTILEVER').max(),b('D_C2_CANTILEVER').max())
    riser=min(b(k).min() for k in M if k.startswith('RUBBER_RISER'))
    up=6.
    return dict(slope=slope,initial_vertical_clearance=low-c,park_vertical_clearance=low-c-80*slope,
                test_vertical_shift=up,additional_rise_for_80=80*slope,
                test_clearance_to_beams_vertical=low+up-c,
                test_lower_bound_normal_to_beams=(low+up-c)*np.cos(np.deg2rad(16)),
                test_clearance_to_risers_normal=(riser-b('T07_AL_PERFORATED_TRAY').max()-up)*np.cos(np.deg2rad(16)),
                note="Full plane envelope vs both tube walls. Test shifts plate +6 and follows slope, laptop follows slope only. Excludes slides, joints, real supports, tolerances, hands and cover.")
def hands():
    rows,_=model.pose_rows('rest')
    out={}
    for k in ['LAPTOP_BASE','K07_PASSIVE_FLAP_CLOSED']:
        other=M[k];f=vtk.vtkImplicitPolyDataDistance()
        f.SetInput(model.poly(vert(other),other['faces']))
        out[k]={}
        for r in rows:
            if not r['id'].startswith(('M_HAND','M_FOREARM')):continue
            ds=np.array([f.EvaluateFunction(p) for p in vert(r)])
            inside=vtk.vtkSelectEnclosedPoints()
            inside.SetInputData(model.poly(vert(r),r['faces']))
            inside.SetSurfaceData(model.poly(vert(other),other['faces']))
            inside.SetTolerance(1e-6)
            inside.Update()
            out[k][r['id']]=dict(inside_vertex_count=sum(inside.IsInside(i) for i in range(len(ds))),
                                 nearest_vertex_mm=round(float(np.abs(ds).min()),3))
    return out
if __name__=='__main__':
    print(json.dumps(dict(section=cuts(),thigh_width_y=np.ptp(vert(M['M_THIGH1'])[:,1]),
                          desk_plane=tray(),head_yaw=head(),e01_rest_screen=hands()),indent=2,allow_nan=False))
