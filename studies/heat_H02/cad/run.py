"""H02 unloaded insert fit. No material qualification, tolerances or live wiring."""
from pathlib import Path
from itertools import combinations
import importlib.util
import json
import sys
from xml.etree import ElementTree as ET

import cadquery as cq
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
R10 = ROOT / 'revisions/R10'
spec = importlib.util.spec_from_file_location('fit01', ROOT / 'studies/heat_H01/placement/run.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

# s = coordinate in R10 plane from the old head edge; h = 0 at old top face.
# Channels ordered by function, U in original cassette frame, Z at back outlets.
LAYOUT = {
    'back': ('B10_RAMP', 'SV003', 0., 320., 6., (
        ('W03', 250., 245.), ('W05', 200., 205.), ('W08', 100., 165.))),
    'seat': ('F10_DECK', 'SV004', 85., 345., 14.5, (
        ('W04', 172.5, None), ('W06', 302.5, None), ('W09', 120., None)))}
EPS = 1.e-3  # numeric volume residual, mm³


def require(ok, *info):
    if not ok:
        raise ValueError(info)


def load(file):
    asm = cq.Assembly.load(str(file))
    return {k: v.obj.located(v.loc) for k, v in asm.objects.items() if v.obj}


def vertices(obj):
    return np.array([v.Center().toTuple() for v in obj.Vertices()])


def box(a, b):
    return cq.Solid.makeBox(*map(float, np.subtract(b, a)), cq.Vector(*a))


def add_frame(old):
    top = max((f for f in old.Faces() if f.normalAt().z > 0), key=lambda f: f.Area())
    n = np.array(top.normalAt().toTuple())
    frame = np.array([np.cross([0, 1, 0], n), [0, 1, 0], n])
    v = vertices(old) @ frame.T
    origin = np.array([min(v[:, 0]), 0., max(v[:, 2])])
    require(np.allclose(frame @ frame.T, np.eye(3)), 'frame')
    require(np.allclose(np.ptp(v, axis=0)[1:], [420., 5.]), 'old plate')

    def xyz(s, y, h):
        return (np.array([s, y, h]) + origin) @ frame

    def local(s1, s2, y1, y2, h1, h2):
        corners = [xyz(s, y, h1) for s, y in [(s1, y1), (s2, y1), (s2, y2), (s1, y2)]]
        ring = cq.Wire.makePolygon([cq.Vector(*p) for p in corners], close=True)
        return cq.Solid.extrudeLinear(ring, [], cq.Vector(*((h2 - h1) * n)))

    return frame, origin, xyz, local


def manikin(poses, frame, solid):
    # All vertices lie on the same side of a support plane for each examined mesh.
    # min over mesh lower bounds <= distance <= min of actual vertex witnesses.
    v = vertices(solid) @ frame.T
    lo, hi = v.min(axis=0), v.max(axis=0)
    result = {}
    for pose, bodies in poses.items():
        bounds = []
        for mesh in bodies:
            q = np.asarray(mesh['vertices_mm']) @ frame.T
            lower, i = audit.support(q, lo, hi)
            upper = np.linalg.norm(q[i] - q[i].clip(lo, hi))
            require(0 < lower <= upper + 1.e-5, pose, mesh['id'])
            bounds.append((lower, upper, mesh['id']))
        _, upper, name = min(bounds, key=lambda row: row[1])
        result[pose] = dict(lower=min(b[0] for b in bounds), upper=upper, witness=name)
    return result


def only_solid(shape):
    solids = shape.Solids()
    require(len(solids) == 1 and shape.isValid(), 'invalid split', len(solids))
    return solids[0]


def seam_report(shape, lines):
    nearest = {}
    for label, edge in lines:
        nearest[label] = min(nearest.get(label, np.inf), shape.distance(edge))
    return {name: nearest[name] for name in sorted(nearest)}


def slots_for(zone, paths, host, xyz, local, work, lines, existing, allowance):
    slots, data = {}, {}
    for name, s, end_z in paths:
        edge = -386. if zone == 'back' else -400.
        slot = local(s - 8, s + 8, edge, -200., -5., 0.)
        require(abs(slot.intersect(host).Volume()-(-200.-edge)*16*5) < EPS, name, 'inner')
        center = xyz(s, -200., -2.5)
        path = [center]
        if zone == 'back':
            # Hood blocks a straight left exit. Recessed side channels turn down and
            # towards the open end of the ramp. No through-holes in the removable hood.
            x, y, z = xyz(s, -384.5, -2.5)
            leg = box((x-8, -386, end_z-8), (x+8, -383, z+20))
            leg = leg.intersect(local(-50, 510, -410, -370, -750, 0))
            turn = box((x, -386, end_z-8), (845, -383, end_z+8))
            slot = only_solid(slot.fuse(leg, turn).clean())
            path.extend([[x, y, z], [x, y, end_z], [845., y, end_z]])
            probe = box((845., -386, end_z-8), (885., -383, end_z+8))
        else:
            x, y, z = xyz(s, -400., -2.5)
            path.append([x, y, z])
            probe = box((x-8, -440, z-2.5), (x+8, y, z+2.5))
        require(abs(slot.intersect(host).Volume()-slot.Volume()) < EPS, name, 'outside host')
        # Exclude intended host and obsolete reservations. Check only a straight
        # 40 mm extension, not any subsequent external run up to a connector.
        omit = 'B10_RAMP' if zone == 'back' else 'F10_DECK'
        near = {k: probe.distance(sh) for k, sh in work.items()
                if k != omit and not k.startswith('EH08_')}
        nearest = min(near, key=near.get)
        require(near[nearest] >= 1.999, name, 'blocked', nearest)
        line_gaps = seam_report(probe, lines)
        slot_gaps = seam_report(slot, lines)
        seam_reserve = min(min(slot_gaps.values()), min(line_gaps.values())) - allowance
        require(seam_reserve >= 1.999, name, 'insufficient margin', seam_reserve)
        other_gap = min(min(w.distance(slot), w.distance(probe)) for w in existing)
        require(other_gap > 3, name, 'other harness')
        nearest_seam = min(line_gaps, key=line_gaps.get)
        data[name] = dict(s_mm=s, path_xyz_mm=np.asarray(path).tolist(),
                          transverse_LWH_mm=[-200.-edge,16,5],
                          exit_WH_mm=[16,3 if zone == 'back' else 5],
                          channel_to_P2_axis_mm=min(slot_gaps.values()), margin_after_allowance_mm=seam_reserve,
                          length_no_bends_mm=np.linalg.norm(np.diff(path, axis=0), axis=1).sum(),
                          removed_cm3=slot.Volume()/1000, other_R10_axes_min_mm=other_gap,
                          exit_40mm_nearest=nearest, exit_40mm_gap_mm=near[nearest],
                          exit_nearest_P2=nearest_seam, exit_to_P2_axis_mm=line_gaps[nearest_seam])
        slots[name] = slot
    ligament = min(s.distance(t) for s, t in combinations(slots.values(), 2))
    require(ligament > 10, 'overlap of slots', zone, ligament)
    return slots, data, ligament


def export_and_check(file, items):
    assembly = cq.Assembly(name=file.stem)
    for k, v in items.items():
        color = (.75, .65, .52)
        if k.endswith('DUMMY'):
            color = (.28, .52, .48)
        elif k.endswith('COVER'):
            color = (.91, .83, .70)
        assembly.add(v, name=k, color=cq.Color(*color))
    assembly.export(str(file))
    out = load(file)
    require(items.keys() == out.keys(), 'STEP names', file.name)
    volumes = {}
    for k, v in out.items():
        only_solid(v)
        require(abs(v.Volume() - items[k].Volume()) < EPS, 'volume', k)
        require((v.Center() - items[k].Center()).Length < 1.e-5, 'position', k)
        volumes[k] = v.Volume()/1000
    return out, dict(solids=len(out), volumes_cm3=volumes)


def clean(data):
    if isinstance(data, (float, np.floating)):
        value = round(float(data), 5)
        return value if value else 0.
    if isinstance(data, dict):
        return {k: clean(v) for k, v in data.items()}
    if isinstance(data, list):
        return [clean(item) for item in data]
    return data


def check_coupon(out, zones):
    # The A4 drawing is a scale template for two fabric coupons, never the P2 master.
    raw = (HERE / 'H02_ports.svg').read_bytes()
    page = ET.fromstring(raw)
    require([page.get(k) for k in ('width','height','viewBox')] ==
            ['297mm','210mm','0 0 297 210'], 'coupon scale')
    for zone, data in zones.items():
        for name, path in data['channels'].items():
            rect = page.find(f".//*[@id='{name}']")
            x, y, w, h = [float(rect.get(k)) for k in ('x','y','width','height')]
            along, lateral, z = path['path_xyz_mm'][-1]
            if zone == 'back':
                expect = [424+lateral, 292-z, *path['exit_WH_mm'][::-1]]
            else:
                expect = [along-998, 286-z, *path['exit_WH_mm']]
            require(np.allclose([x+w/2, y+h/2, w, h], expect, atol=.001, rtol=0),
                    name, 'coupon position')
    (out / 'H02_ports.svg').write_bytes(raw)


def run(out):
    out.mkdir(exist_ok=True, parents=True)
    core = load(R10 / 'generated/cad/Lezhandr_R10_core.step')
    work = load(R10 / 'generated/cad/Lezhandr_R10_closed.step')
    routes = audit.read('generated/routes.json')
    axes = [cq.Wire.makePolygon([cq.Vector(*p) for p in wire['points_mm']], close=False)
            for wire in routes if wire['id'][:3] in {'W01', 'W02', 'W07'}]
    lines = [(k, cq.Edge.makeLine(cq.Vector(*a), cq.Vector(*b))) for k, a, b in audit.seams()]
    allowances = {p['seam_allowance_mm'] for p in audit.read('generated/P2/pieces.json')
                  if p['parent'] in ('B10_RAMP','B10_LUMBAR','F10_DECK')}
    require(allowances == {12}, 'P2 allowances changed')
    allowance = allowances.pop()
    people = audit.poses.get_poses()
    require(len(people) == 10, 'poses')
    inserts, details, cutouts = {}, {}, {}
    for zone, (host_name, zipper, a, b, height, paths) in LAYOUT.items():
        old = core.pop('EH08_' + zone.upper() + '_CASSETTE')
        host = core.pop(host_name)
        frame, origin, xyz, local = add_frame(old)
        dummy = local(a, b, -200., 200., -5., 0.)
        active = local(a+20, b-20, -180., 180., -5., 0.)
        cover = local(a-20, b+20, -400., 400., 0., height)
        require(abs(host.intersect(dummy).Volume() - dummy.Volume()) < EPS, 'fit', zone)
        require(abs(host.intersect(cover).Volume() - cover.Volume()) < EPS, 'cover', zone)
        require(core['B10_LUMBAR'].distance(dummy) > 0., 'lumbar', zone)
        slots, slot_info, web = slots_for(zone, paths, host, xyz, local, work, lines, axes, allowance)
        tag = 'H02_' + zone.upper()
        panel = []
        if zone == 'back':
            # The 14 mm cheek both protects the side passage from J021 and opens for fitting.
            side = only_solid(host.intersect(box((200,-400,0),(850,-386,950))).cut(cover).clean())
            panel.append(side)
            inserts[tag+'_SIDE'] = side
        base = only_solid(host.cut(cover, dummy, *panel, *slots.values()).clean())
        cutout = sum(v.Volume() for v in slots.values())
        error = host.Volume()-base.Volume()-dummy.Volume()-cover.Volume()-cutout-sum(s.Volume() for s in panel)
        require(abs(error) < EPS, 'material balance', zone, error)
        inserts[tag+'_DUMMY'] = dummy
        inserts[tag+'_COVER'] = cover
        inserts[tag+'_BASE'] = base
        cutouts[tag] = list(slots.values())
        seam_gap = seam_report(dummy, lines)
        active_gap = seam_report(active, lines)
        edge = next(e for k, e in lines if k == zipper)
        pos = vertices(edge) @ frame.T - origin
        require(np.ptp(pos[:, 0]) < 1.e-5 and np.ptp(pos[:, 1]) >= 360, zipper)
        zip_s = pos[0, 0]
        project = max(a-zip_s, zip_s-b)
        require(project > 30., 'zipper overlap', zipper)
        details[zone] = dict(
            host_original=host_name, host_original_cm3=host.Volume()/1000,
            dummy_s_mm=[a,b], dummy_size_mm=[b-a,400,5], dummy_cm3=dummy.Volume()/1000,
            active_s_mm=[a+20,b-20], active_m2=(b-a-40)*360/1.e6,
            cover_mm=height, cover_size_mm=[b-a+40,800,height],
            datum_xyz_mm=xyz(0.,0.,0.).tolist(), axis_s=frame[0].tolist(), normal=frame[2].tolist(),
            to_lumbar_mm=dummy.distance(core['B10_LUMBAR']),
            service=zipper, service_s_mm=zip_s, service_to_dummy_projected_mm=project,
            service_to_active_projected_mm=project+20, service_to_cover_projected_mm=project-20,
            to_seams_3D_mm=seam_gap, active_to_seams_3D_mm=active_gap,
            pose_bounds_mm=manikin(people, frame, dummy), channels=slot_info,
            min_web_mm=web, slot_void_cm3=cutout/1000,
            base_cm3=base.Volume()/1000, volume_balance_mm3=error)
    full, checked = export_and_check(out/'Lezhandr_H02_cold.step', {**core, **inserts})
    subset, reduced = export_and_check(out/'Lezhandr_H02_inserts.step', inserts)
    require(len(full) == 14 and len(subset) == 7, 'solid counts')
    tested = 0
    for loaded in [full, subset]:
        for i, j in combinations(loaded, 2):
            if i in inserts or j in inserts:
                overlap = loaded[i].intersect(loaded[j]).Volume()
                require(abs(overlap) < EPS, 'STEP interference', i, j, overlap)
                tested += 1
        for tag, slots in cutouts.items():
            for slot in slots:
                for suffix in ('_DUMMY','_BASE','_COVER','_SIDE'):
                    if tag+suffix not in loaded:
                        continue
                    require(abs(loaded[tag+suffix].intersect(slot).Volume()) < EPS,
                            'blocked passage', tag, suffix)
    check_coupon(out, details)
    result = clean(dict(scope='Cold geometry only. Nominal seam exclusion only. No live cables, bends, compression or hardware.',
                        seam_exclusion_mm=allowance, back_cheek_mm=14,
                        zones=details, pair_tests_after_STEP=tested, cold=checked, inserts=reduced))
    (out/'results.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    print('H02 cold CAD:', tested, 'imported shape pairs. No physical or thermal qualification.')
    return result


if __name__ == '__main__':
    run(Path(sys.argv[1]))
