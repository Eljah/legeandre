#!/usr/bin/env python3
"""Read-only audit of E01 using R08 meshes. Print JSON in millimetres.

Only the original pose and assembly generators are reused. The section rays,
matched seam, reach, distortion and candidate motion tests are new.
Run from any working directory with NumPy, SciPy and VTK installed.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
E01 = ROOT / 'studies/exit_E01'
os.environ['LEZHANDR_INPUT'] = str(ROOT / 'revisions/R08')
sys.path.insert(0, str(E01 / 'source'))
import exit_model as model  # noqa: E402

C1, C2 = 'D_C1_CANTILEVER', 'D_C2_CANTILEVER'
TRAY = 'T07_AL_PERFORATED_TRAY'
QUILT = 'L08_CONTINUOUS_COVER'
WRAP = 'S08_WRAP_1'


def vert(row):
    return np.asarray(row['vertices_mm'], dtype=float)


def z_interval(row, x, y):
    """Intersect vertical line with actual triangles, merging coincident hits.

    The chosen witnesses have two crossings in each mesh (one solid interval).
    A ray through the hollow core of the tube would need separate intervals.
    """
    a, b, c = vert(row)[np.asarray(row['faces'])].transpose(1, 0, 2)
    u, v, d = b - a, c - a, [x, y, 0] - a

    def area(p, q):
        return p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]

    den = area(u, v)
    with np.errstate(divide='ignore', invalid='ignore'):
        s, t = area(d, v) / den, area(u, d) / den
        keep = (abs(den) > 1e-9) & (s >= 0) & (t >= 0) & (s + t <= 1)
        z = (a[:, 2] + s * u[:, 2] + t * v[:, 2])[keep]
    result = np.unique(z.round(8))
    if len(result) != 2:
        raise ValueError(f"Expected two face crossings for {row['id']} at {x},{y}: {z}")
    return result


def desk():
    # s02 moves the tray and laptop only. Include the midpoint on that translation.
    samples = []
    for fraction in [0, .5, 1]:
        rows, _ = model.frame_rows(dict(model.SEQUENCES[2], park=fraction))
        by_id = {r['id']: r for r in rows}
        for name, x in [(C1, 1121), (C2, 1368)]:
            y = -300
            wall = z_interval(by_id[name], x, y)
            plate = z_interval(by_id[TRAY], x, y)
            dz = min(wall[1], plate[1]) - max(wall[0], plate[0])
            samples.append(dict(dx=80*fraction, x=x, y=y, part=name,
                                wall_z=wall, tray_z=plate, common_z_length=max(0., dz),
                                vertical_gap=max(0., -dz)))
    return {'rays': samples,
            'tray_plane_drop_at_fixed_xy': samples[0]['tray_z'][0] - samples[-2]['tray_z'][0],
            'scope': 'Local common Z interval, not a penetration depth or volume.'}


def hinge():
    def referenced(row):
        return vert(row)[np.unique(row['faces'])]

    # VTK clipping retains some unused points. Only compare shared vertices.
    edge = referenced(model.PANEL)
    edge = edge[np.abs(edge[:, 2] - 140.) < 1e-3]
    dist, _ = cKDTree(referenced(model.SHELL)).query(edge)
    edge = edge[dist < 1e-5]
    moved = model.move_side(edge, 1.)
    gap = np.linalg.norm(moved - edge, axis=1)
    i = gap.argmax()
    return dict(matched_points=len(edge), median_displacement=np.median(gap),
                max_displacement=gap[i], stationary_xyz=edge[i], moved_xyz=moved[i],
                scope='Separation of corresponding vertices at Z=140, not the width of a physical opening.')


def seat_contact():
    """Bound the vertical clearance of the pelvis from the surroundings in 08.

    For possible support, a pair of triangles must have overlapping XY bounding
    boxes. For every such pair, the Z minimum of the pelvis triangle minus the Z
    maximum of the other triangle bounds the vertical separation from below.
    """
    rows, q = model.frame_rows(model.SEQUENCES[8])
    pelvis = next(r for r in rows if r['id'] == 'M_PELVIS')
    panel = next(r for r in rows if r['id'] == model.PANEL['id'])
    triangles = vert(pelvis)[np.asarray(pelvis['faces'])]
    lo, hi = triangles.min(1), triangles.max(1)
    bounds = {}
    for row in rows:
        if row['group'] == 'human' or not len(row['faces']):
            continue
        other = vert(row)[np.asarray(row['faces'])]
        a, b = other.min(1), other.max(1)
        near = ((b[:, :2] >= lo.min(0)[:2]).all(1)
                & (a[:, :2] <= hi.max(0)[:2]).all(1))
        if not near.any():
            continue
        intersect = ((b[near, None, :2] >= lo[None, :, :2]).all(2)
                     & (a[near, None, :2] <= hi[None, :, :2]).all(2))
        if intersect.any():
            bounds[row['id']] = (lo[None, :, 2] - b[near, None, 2])[intersect].min()
    xy = q['hip'][:2]
    pelvis_z = z_interval(pelvis, *xy)[0]
    panel_z = z_interval(panel, *xy)[1]
    return dict(hip_xy=xy, pelvis_bottom_z=pelvis_z, panel_top_z=panel_z,
                gap_at_hip_xy=pelvis_z-panel_z, gap_lower_bounds=bounds,
                floor_gap_lower_bound=lo[:, 2].min(),
                scope='Pelvis only vs non-human E01 meshes. No force or balance model.')


def distortion(name, transform, fraction):
    row = model.BYID[name]
    v, f = vert(row), np.asarray(row['faces'])
    edges = np.unique(np.sort(np.vstack([f[:, [i, (i+1) % 3]] for i in range(3)]),
                              axis=1), axis=0)

    def lengths(points):
        return np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1)

    before, after = lengths(v), lengths(transform(v, fraction))
    large = before > 20
    ratio = after[large] / before[large]

    def witness(i):
        return {'indices': edges[large][i], 'initial': before[large][i],
                'final': after[large][i], 'ratio': ratio[i]}

    return dict(part=name, fraction=fraction, edges_over_20mm=len(ratio),
                count_growing_over_5pct=int((ratio > 1.05).sum()),
                minimum=witness(ratio.argmin()), maximum=witness(ratio.argmax()))


def tube_hits(points, tube):
    """Strict interior of an axis-aligned hollow rectangular profile along Y."""
    x, y, z = [np.unique(c) for c in vert(model.BYID[tube]).T]
    if (len(x), len(y), len(z)) != (4, 2, 4):
        raise ValueError('Unexpected tube dimensions')
    a, b, c = points.T
    # Deduct the open central channel. Exclude near-boundary points.
    margin = 1.e-5
    outside_core = ((a < x[1]-margin) | (a > x[2]+margin)
                    | (c < z[1]-margin) | (c > z[2]+margin))
    bounds = np.array([[x[0], y[0], z[0]], [x[-1], y[-1], z[-1]]])
    inner = ((points > bounds[0] + margin) & (points < bounds[1] - margin)).all(axis=1)
    return np.flatnonzero(inner & outside_core)


def quilt():
    v = vert(model.BYID[QUILT])
    out = []
    for t in np.linspace(0, 1, 41):
        p = model.move_quilt(v, t)
        for tube in [C1, C2]:
            hits = tube_hits(p, tube)
            if len(hits):
                out.append(dict(fraction=t, part=tube, vertex_count=len(hits),
                                vertex_index=int(hits[0]), xyz=p[hits[0]]))
    return out


def poses():
    result = []
    for i, state in enumerate(model.SEQUENCES):
        rows, q = model.pose_rows(state['pose'])
        doc = json.loads((E01 / f'checks/pose_{i:02}.json').read_text(encoding='utf-8'))
        if doc['settings'] != state or any(not np.allclose(doc['joints_mm'][k], v,
                                                         rtol=0, atol=1e-6) for k, v in q.items()):
            raise ValueError('E01 stored pose mismatch at ' + state['id'])
        result.append(({r['id']: vert(r) for r in rows}, q))
    return result


def reach(pose):
    mesh, q = pose
    out = {}
    box = vert(model.BYID['ZIP_PULL_1740'])
    for sy in ['1', '-1']:
        shoulder, elbow, wrist = [q[p+sy] for p in ('sho', 'elbow', 'wrist')]
        reach_max = (np.linalg.norm(shoulder - elbow) + np.linalg.norm(elbow - wrist)
                     + np.linalg.norm(mesh['M_HAND'+sy] - wrist, axis=1).max())
        nearest = np.clip(shoulder, box.min(axis=0), box.max(axis=0))
        lower = np.linalg.norm(nearest - shoulder)
        out['right' if sy == '1' else 'left'] = dict(reach_upper=reach_max,
                distance_to_tab_lower=lower, deficit_lower=lower-reach_max)
    return out


def body_rays():
    """Check non-adjacent rigid body envelopes at published poses, without interpolation."""
    rays = []
    for state, x, y, a, b in [
            (0, 871, 161, 'M_TORSO', 'M_FOREARM1'),
            (3, 958, -136, 'M_TORSO', 'M_HAND-1'),
            (7, 1100, 534, 'M_THIGH1', 'M_HAND1'),
            (8, 1112, 1019, 'M_THIGH-1', 'M_HAND-1'),
            (9, 904, 1971, 'M_THIGH1', 'M_HAND1')]:
        rows, _ = model.pose_rows(model.SEQUENCES[state]['pose'])
        by_id = {r['id']: r for r in rows}
        u, v = z_interval(by_id[a], x, y), z_interval(by_id[b], x, y)
        common = max(0., min(u[1], v[1]) - max(u[0], v[0]))
        rays.append(dict(state=f'{state:02}', x=x, y=y, body_z={a: u, b: v},
                         common_z_length=common))
    return rays


def interpolate(pose0, pose1):
    """Counterexample path only. Rigid links, linear pelvis, shortest 3D rotations.

    Recover the endpoint rotations from identical mesh vertex IDs by a rigid fit.
    Each child attaches to the rotated parent joint. Check against exact endpoints.
    No assumptions of joint limits, active balance or contact control.
    """
    p0, q0 = pose0
    p1, q1 = pose1
    links = [('M_TORSO', 'hip', ['sho1', 'sho-1']), ('M_PELVIS', 'hip', ['hip1', 'hip-1'])]
    for sign in ('1', '-1'):
        links.extend([(n+sign, base+sign, [tip+sign] if tip else []) for n, base, tip in
                      [('M_ARM', 'sho', 'elbow'), ('M_FOREARM', 'elbow', 'wrist'),
                       ('M_HAND', 'wrist', None), ('M_THIGH', 'hip', 'knee'),
                       ('M_SHIN', 'knee', 'ankle'), ('M_FOOT', 'ankle', None)]])
    rotations = {}
    for name, base, _ in links:
        rot, _ = Rotation.align_vectors(p1[name] - q1[base], p0[name] - q0[base])
        rotations[name] = rot.as_rotvec()

    def sample(t):
        q = {'hip': q0['hip'] + t*(q1['hip']-q0['hip'])}
        parts = {}
        for name, base, tips in links:
            rot = Rotation.from_rotvec(rotations[name] * t)
            parts[name] = q[base] + rot.apply(p0[name] - q0[base])
            for tip in tips:
                q[tip] = q[base] + rot.apply(q0[tip] - q0[base])
        return parts

    if any(abs(p1[n] - p).max() > 1e-5 for n, p in sample(1).items()):
        raise ValueError('Rigid interpolation failed endpoint check')
    return sample


def interpolated_test(data, start):
    sample = interpolate(data[start], data[start+1])
    found = {}
    floor = (np.inf, None, None)
    for t in np.linspace(0, 1, 21):
        for name, points in sample(t).items():
            if points[:, 2].min() < floor[0]:
                floor = (points[:, 2].min(), name, t)
            for tube in [C1, C2]:
                hits = tube_hits(points, tube)
                if len(hits):
                    entry = found.setdefault((name, tube), dict(link=name, tube=tube,
                                             hit_fractions=[], peak_count=0))
                    entry['hit_fractions'].append(t)
                    if len(hits) > entry['peak_count']:
                        entry.update(peak_count=len(hits), peak_fraction=t,
                                     witness_index=int(hits[0]), witness_xyz=points[hits[0]])
    return dict(transition=f'{start:02}-{start+1:02}', hits=list(found.values()),
                lowest_z=floor[0], lowest_link=floor[1], lowest_fraction=floor[2])


def report():
    data = poses()
    return {
        'units': 'mm except ratios, counts, indices and fractions',
        'stored_poses_reproduced': len(data),
        'distinct_skeleton_configs': len({s['pose'] for s in model.SEQUENCES}),
        'desk': desk(),
        'hinge_06': hinge(),
        'pelvis_support_08': seat_contact(),
        'mannequin_envelope_overlaps_at_selected_rays': body_rays(),
        'reach_03_fixed_shoulders_to_ZIP_PULL_1740_without_extension': reach(data[3]),
        'feet_07_min_y': {name: min(data[7][0][name][:, 1]) for name in ('M_FOOT1', 'M_FOOT-1')},
        'original_shell_max_y': vert(model.BYID['O08_SMOOTH_LOWER'])[:, 1].max(),
        'mesh_distortion_not_fabric_strain': [distortion(WRAP, model.move_shoulder, 1.),
                                               distortion(QUILT, model.move_quilt, .5)],
        'quilt_vertices_in_tube_walls_41_samples': quilt(),
        'alternative_motion_scope': ('Not part of E01. A single candidate path, not a proof of '
            'inevitability. Linear hip and shortest rotation of each rigid link. At 21 fractions '
            'per transition, test torso, pelvis and limbs against both tube walls and floor. '
            'No continuous, biomechanical or cloth simulation.'),
        'alternative_motion': [interpolated_test(data, i) for i in (6, 7, 8)]
    }


def native(o):
    if isinstance(o, np.ndarray):
        return native(o.tolist())
    if isinstance(o, dict):
        return {k: native(v) for k, v in o.items()}
    if isinstance(o, list):
        return [native(v) for v in o]
    if isinstance(o, (float, np.floating)):
        return round(float(o), 6)
    return o


if __name__ == '__main__':
    print(json.dumps(native(report()), indent=2, allow_nan=False))
