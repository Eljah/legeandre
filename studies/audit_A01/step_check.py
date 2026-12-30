"""OpenCascade STEP checks, in millimetres. Original solids, no rebuilt STEP."""
from pathlib import Path
import json
import sys
import cadquery as cq

CAD=Path(__file__).resolve().parents[2]/"revisions/R08/cad"

def load(state):
    a=cq.Assembly.load(str(CAD/f"Lezhandr_R08_{state}.step"))
    return {n:o.obj.located(o.loc) for n,o in a.objects.items() if o.obj is not None}

def common(a,b):
    cut=a.intersect(b)
    if not cut.isValid():
        raise RuntimeError("Invalid intersection")
    return round(sum(s.Volume() for s in cut.Solids())/1000,5)

def run():
    parts=load('interior')
    assert len([k for k in parts if k.startswith('M_')])==16
    result={"scope":"R08 STEP interior and open. Pairwise volumes must not be summed. No contact physics.",
            "cadquery":cq.__version__,"traces":[],"cassette_minimum_mm":{},
            "tray_cantilever_cm3":{},"laptop_body_cm3":{},"riser_clearance_mm":{}}
    tray=parts['T07_AL_PERFORATED_TRAY']
    for dx in (0,40,80):
        t=tray.translate((dx,0,0))
        result["tray_cantilever_cm3"][str(dx)]=[common(t,parts[f'D_C{i}_CANTILEVER']) for i in (1,2)]
    print(result["tray_cantilever_cm3"],file=sys.stderr,flush=True)
    for name,o in parts.items():
        if name.startswith('RUBBER_RISER'):
            result['riser_clearance_mm'][name]=[round(o.distance(c),5) for c in (tray,parts['LAPTOP_BASE'])]
        if name.startswith(('M_FOREARM','M_HAND')):
            result['laptop_body_cm3'][name]=common(o,parts['LAPTOP_BASE'])
        if name.startswith('EH08'):
            distances={n:round(o.distance(s),6) for n,s in parts.items() if n.startswith('M_')}
            result['cassette_minimum_mm'][name]=min(distances.values())
            result[name]=distances
    # Distances to the actual spline centreline in the interior model. A wire has nominal radius 3 mm.
    # Exact centreline clearance is sufficient for this screen. End connections are not present.
    for name in (n for n in parts if n.startswith('W0')):
        curve=parts[name]
        group={n:shape for n,shape in parts.items() if n.startswith(('D_C','D_BASE','D_JOINT','D_ADJUSTER'))}
        ds={k:round(curve.distance(v),4) for k,v in group.items()}
        closest=min(ds,key=ds.get)
        result["traces"].append(dict(cable=name,nearest_frame=closest,axis_distance_mm=ds[closest],
                                     nominal_clearance_mm=round(ds[closest]-3,4)))
    print(result['traces'],file=sys.stderr,flush=True)
    shell=load('open')
    assert all(k in shell for k in ('M_TORSO','L08_CONTINUOUS_COVER'))
    result['quilt_torso_cm3']=common(shell['L08_CONTINUOUS_COVER'],shell['M_TORSO'])
    result['blanket_vs_frame_cm3']={k:common(shell['L08_CONTINUOUS_COVER'],shell[k]) for k in (
        'D_C1_CANTILEVER','D_C2_CANTILEVER','D_C1_LEFT_COLUMN','D_C2_LEFT_COLUMN')}
    result['desk_spacers_in_R08']=[k for k in shell if k.startswith('T07_EDGE_SPACER_')]
    result['open_has_heaters']=any(k.startswith('EH08') for k in shell)
    result['interior_has_cover']='L08_CONTINUOUS_COVER' in parts
    return result

if __name__=='__main__':
    print(json.dumps(run(),indent=2,allow_nan=False))
