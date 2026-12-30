"""R10 static cable axes, nominal endpoints and root split for the removable bolster."""
from pathlib import Path
from itertools import combinations
import cadquery as cq
import interfaces


def _wire(points):
    return cq.Wire.makePolygon([cq.Vector(*map(float,p)) for p in points], close=False)


def _surface_distance(point, solid):
    return cq.Vertex.makeVertex(*point).distance(cq.Compound.makeCompound(solid.Faces()))


def run(parts, out):
    out = Path(out)/'cad'
    out.mkdir(parents=True, exist_ok=True)
    assembly = cq.Assembly(name='Lezhandr_R10_routes')
    for name in ['J10_EXTERNAL','EH08_BACK_CASSETTE','EH08_SEAT_CASSETTE']:
        assembly.add(parts[name][0], name=name, color=cq.Color(.65,.46,.30))
    axes = {}
    rows = {}
    for r in interfaces.routes():
        k, pts = r['id'], r['points_mm']
        w = axes[k] = _wire(pts)
        is_desk = k.startswith(('W01','W02'))
        target = 'LAPTOP_BASE' if is_desk else r['end']
        vertex = pts[-1]
        gaps = {}
        if target == 'Z01':
            # Junction at the outside of the removable bolster. Release lower lead from external keeper.
            # Detach both pairs by hand before lifting the bolster. The upper lead leaves with it.
            idx = pts.index((1035,394,258))
            split = dict(position_mm=list(pts[idx]), name='J10_Z01_RELEASE',
                         action='Hand-disconnect NC and diagnostic pairs before releasing the right bolster',
                         base_exit_mm=_surface_distance(pts[idx-1],parts['F10_DECK'][0]))
            for label, section in [('BASE',pts[:idx+1]),('REMOVABLE',pts[idx:])]:
                s = _wire(section)
                assembly.add(s,name=k+'_'+label,color=cq.Color(.86,.57,.11))
                split[label+'_axis_mm']=s.Length()
            gaps = {i:_surface_distance(vertex,parts[i][0]) for i in ['B10_R','L10_QUILT']}
        else:
            assembly.add(w,name=k,color=cq.Color(.19,.48,.52) if k.startswith(('W02','W05','W06'))
                         else cq.Color(.59,.21,.17))
            gaps[target] = _surface_distance(vertex,parts[target][0])
        gaps['J10_EXTERNAL'] = _surface_distance(pts[0],parts['J10_EXTERNAL'][0])
        # End contacts are intentional. End runs remain outside receiver Y bounds.
        if target!='Z01':
            limit=parts[target][0].BoundingBox().ymin
            if max(p[1] for p in pts[:-1])>=limit:
                raise ValueError(k+' approaches receiver from inside')
        distances = [(w.distance(s),i) for i,(s,g) in parts.items()
                     if g in {'column','pad','desk','screen','laptop','keys','heater'} and i!=target]
        d, nearest = min(distances)
        rows[k] = dict(axis_mm=w.Length(),endpoint_gaps_mm=gaps,
                       nearest_other_part=nearest,axis_gap_mm=d,nominal_6mm_cable_gap_mm=d-3)
        if max(gaps.values())>.05 or d<3 or abs(w.Length()-r['length_mm'])>.001:
            raise ValueError((k,rows[k]))
    gap,a,b=min((axes[i].distance(axes[j]),i,j) for i,j in combinations(axes,2))
    if gap<23 or split['base_exit_mm']>.05:
        raise ValueError((gap,a,b,split))
    f=out/'Lezhandr_R10_routes.step'
    assembly.export(str(f))
    shape=cq.importers.importStep(str(f)).val()
    if not shape.isValid() or len(shape.Solids())!=3:
        raise ValueError('Invalid wiring STEP')
    # Solid counts alone cannot detect a missing free wire during STEP import.
    def signature(e):
        return tuple(sorted(tuple(round(x,4) for x in v.toTuple())
                            for v in (e.startPoint(), e.endPoint())))
    exported={signature(e) for e in shape.Edges() if e.geomType()=='LINE'}
    segments={signature(e) for w in axes.values() for e in w.Edges()}
    if not segments.issubset(exported):
        raise ValueError('Missing STEP axis segments: '+str(segments-exported))
    return dict(routes=rows, release=split,minimum_axis_spacing_mm=gap,closest_pair=[a,b],
                step_segments_read_back=len(segments),
                minimum_other_axis_gap_mm=min(r['axis_gap_mm'] for r in rows.values()),
                file=f.name,step_valid=True,
                scope='Stationary work setup. Connector bodies and port positions unverified. '
                      'No bend, textile compression or moving cable validation. '
                      'Disconnect desk leads and remove loose ends before slide travel.')


if __name__=='__main__':
    import json,model,sys
    print(json.dumps(run(model.build(),Path(sys.argv[1])),indent=2))
