"""H02 port envelopes on P2 unfolded covers. Reference marks only. Never CUT."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Polygon, box

ROOT = Path(__file__).resolve().parents[2]
P2 = ROOT / 'revisions/R10/generated/P2'
H02 = ROOT / 'studies/heat_H02/cad'
EPS = 1e-5
CONFIG = {
    'back': ('B10_RAMP_M', 'J021', {'W03', 'W05', 'W08'}),
    'seat': ('F10_DECK_M_P01', 'J001', {'W04', 'W06', 'W09'}),
}


def check(ok, *what):
    if not ok:
        raise ValueError(('H02 reference mark', *what))


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def develop(panel, corners):
    """Resolve the single planar, isometric P2 grid cell containing all four corners."""
    grid, flat = (np.asarray(panel[k], float) for k in ('grid_mm', 'uv_mm'))
    for a, key in [(grid,'xyz_border_mm'), (flat,'sew_outline_mm')]:
        border = np.vstack((a[:-1,0],a[-1,:-1],a[:0:-1,-1],a[0,:0:-1]))
        check(np.allclose(panel[key], border, atol=EPS, rtol=0), panel['id'], key)
    hits = []
    for i in range(grid.shape[0]-1):
        for j in range(grid.shape[1]-1):
            xyz, uv = [a[i:i+2, j:j+2] for a in (grid, flat)]
            basis = np.array([xyz[1, 0]-xyz[0, 0], xyz[0, 1]-xyz[0, 0]])
            st = np.linalg.lstsq(basis.T, (corners-xyz[0, 0]).T, rcond=None)[0].T
            if np.min(st) < -EPS or np.max(st) > 1+EPS:
                continue
            if not np.allclose(xyz[0, 0]+st@basis, corners, atol=EPS, rtol=0):
                continue
            uv_basis = np.array([uv[1, 0]-uv[0, 0], uv[0, 1]-uv[0, 0]])
            for points, b in ((xyz, basis), (uv, uv_basis)):
                check(np.allclose(points[0, 0]+b.sum(axis=0), points[1, 1], atol=EPS,
                                  rtol=0), panel['id'], 'non-affine cell')
            check(np.allclose(basis@basis.T, uv_basis@uv_basis.T, atol=EPS, rtol=0),
                  panel['id'], 'distortion')
            hits.append(uv[0, 0]+st@uv_basis)
    check(len(hits) == 1, panel['id'], 'ambiguous or missing face', len(hits))
    return hits[0]


def markers():
    """Return six ports in the same local millimetres as pieces.json sew_outline_mm."""
    cad = load(H02/'results.json')
    coupon = ET.parse(H02/'H02_ports.svg').getroot()
    pieces = {p['id']: p for p in load(P2/'pieces.json')}
    seams = {s['id']: s for s in load(P2/'seams.json')}
    out = []
    for zone, (pid, joint, ids) in CONFIG.items():
        data = cad['zones'][zone]
        p, seam = pieces[pid], seams[joint]
        check(p['parent'] == data['host_original'] == seam['parent'], pid, 'host')
        check(p['seam_allowance_mm'] == cad['seam_exclusion_mm'] == 12, pid, 'allowance')
        check(data['channels'].keys() == ids, pid, 'channels')
        sew = Polygon(p['sew_outline_mm'])
        cut = Polygon(p['cut_outline_mm'])
        check(cut.contains(sew), pid, 'CUT/SEW')
        edges = [(seg[k][1]) for seg in seam['segments'] for k in ('a', 'b') if seg[k][0] == pid]
        border = p['sew_outline_mm']
        axis = [LineString([border[i], border[(i+1)%len(border)]]) for i in edges]
        if seam.get('zipper'):
            # SV001 starts and ends inside the straight shared edge of J001.
            check(len(axis) == 1 and seam['start_mm'] == axis[0].length-seam['stop_mm'],
                  pid, 'zipper')
            axis = [LineString([axis[0].interpolate(seam[k]) for k in ('start_mm', 'stop_mm')])]
        seen = []
        for name, ch in data['channels'].items():
            center = np.array(ch['path_xyz_mm'][-1], float)
            w, h = ch['exit_WH_mm']
            port = coupon.find(f".//*[@id='{name}']")
            x, y, a, b = [float(port.get(key)) for key in ('x','y','width','height')]
            if zone == 'back':
                expected = [845, x+a/2-424, 292-y-b/2]
                delta = [0, h, w]
                check([a,b] == [h,w], name, 'back coupon')
            else:
                expected = [x+a/2+998, -400, 286-y-b/2]
                delta = [w, 0, h]
                check([a,b] == [w,h], name, 'seat coupon')
            check(np.allclose(center, expected, rtol=0, atol=EPS), name, 'coupon center')
            corners = center + .5*np.array(delta)*np.array([[-1,-1,-1],[1,1,-1],
                                                           [1,1,1],[-1,-1,1]])
            uv = develop(p, corners)
            lo, hi = uv.min(axis=0), uv.max(axis=0)
            mark = box(*lo,*hi)
            check(np.allclose(hi-lo, [w,h], atol=EPS, rtol=0), name, 'orientation')
            check(abs(Polygon(uv).area-mark.area)<EPS and sew.contains(mark), name, 'outline')
            check(all(mark.disjoint(other) for other in seen), name, 'overlap')
            check(all(mark.disjoint(LineString(s['uv_mm'])) for s in p['paths']),
                  name, 'placement path')
            seen.append(mark)
            edge = seam.get('zipper') or joint
            gap = min(mark.distance(line) for line in axis)
            reserve = gap-p['seam_allowance_mm']
            check(ch['exit_nearest_P2'] == edge and abs(gap-ch['exit_to_P2_axis_mm'])<EPS
                  and abs(sew.boundary.distance(mark)-gap)<EPS, name, 'seam offset')
            check(abs(reserve-ch['margin_after_allowance_mm'])<EPS and reserve>=2-EPS,
                  name, 'margin')
            u, v = np.round(lo, 8).tolist()
            out.append(dict(id=name, piece=pid, reference_only=True,
                            center_mm=np.round((lo+hi)*.5, 8).tolist(), size_mm=[w,h],
                            rect_mm=[[u,v],[u+w,v],[u+w,v+h],[u,v+h]],
                            nearest_seam=edge, gap_mm=round(gap,5), reserve_mm=round(reserve,5)))
    return sorted(out,key=lambda m:m['id'])


if __name__ == '__main__':
    print(json.dumps(markers(), indent=2, ensure_ascii=False))
