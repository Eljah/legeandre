"""Apply E01 rigid motions to STEP solids instead of checking vertices alone."""
import sys, json
sys.dont_write_bytecode=True
from scipy.spatial.transform import Rotation
from step_check import common, load
from exit_check import model
import numpy as np

def run():
    step=load("closed")
    q=model.skeleton("rest")
    out={}
    for side in [-1,1]:
        elbow=model.E0+[0,245*side,0]
        wrist=model.WR0+[0,155*side,0]
        elbow1=q[f'elbow{side}']
        wrist1=q[f'wrist{side}']
        handdir=q[f'handdir{side}']
        for key,old,vec,new,vec1 in [('M_FOREARM',elbow,wrist-elbow,elbow1,wrist1-elbow1),
                                   ('M_HAND',wrist,[np.cos(np.deg2rad(16)),0,np.sin(np.deg2rad(16))],wrist1,handdir)]:
            part=key+str(side)
            rot=Rotation.from_matrix(model.align_vectors(np.array(vec),np.array(vec1))).as_rotvec()
            shape=step[part].translate(tuple(-old)).rotate((0,0,0),tuple(rot),float(np.rad2deg(np.linalg.norm(rot)))).translate(tuple(new))
            out[part]={}
            for k in ('K07_PASSIVE_FLAP_CLOSED','LAPTOP_BASE'):
                a=step[k]
                d=shape.distance(a)
                out[part][k]=dict(gap_mm=round(d,5),intersection_cm3=common(shape,a) if d<1e-6 else 0.)
    return out
if __name__=='__main__':
    print(json.dumps(run(),indent=2))
