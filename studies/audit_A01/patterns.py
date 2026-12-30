"""Read-only checks on the committed R09 sewing set and E01 release planes.

Python 3.10+ and NumPy. Outputs a JSON record of measurements, including
counterexamples. Successful execution does not mean production approval.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import csv
import json
import math
import re

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
R09 = ROOT / 'revisions/R09'
R08 = ROOT / 'revisions/R08'
PAT = R09 / 'patterns'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def inputs():
    lock = read(R09 / 'inputs.lock.json')['input_sha256']
    manifest = read(R09 / 'MANIFEST_SHA256.json')['files']
    bad = [k for k, h in lock.items() if sha256((R08 / k).read_bytes()).hexdigest() != h]
    missing = []
    for item in manifest:
        path = R09 / item['path']
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != item['sha256']:
            missing.append(item['path'])
    return dict(r08_locked=len(lock), r08_mismatch=bad, r09_manifest=len(manifest),
                r09_missing_or_changed=missing)


def triangles(array):
    v = np.asarray(array, dtype=float)
    # Use R09's b-c diagonal, not an alternative quadrilateral interpolation.
    a, b, c, d = v[:-1, :-1], v[1:, :-1], v[:-1, 1:], v[1:, 1:]
    return np.stack([np.stack([a, b, c], 2), np.stack([b, d, c], 2)]).reshape(-1, 3, v.shape[-1])


def metric(pieces):
    results, unconfirmed, flips = [], [], []
    errors, areas = [], []
    max_edge = 0.
    for key, p in pieces.items():
        if 'grid_mm' not in p:
            continue
        if p['stats'].get('solver_converged') is False:
            unconfirmed.append(key)
        uv, xyz = triangles(p['uv_mm']), triangles(p['grid_mm'])
        # Affine interpolation in each triangle. A @ J = B, rows are edges.
        # Singular values of J give the shortest/longest 3D length per mm in 2D.
        A, B = uv[:, 1:] - uv[:, :1], xyz[:, 1:] - xyz[:, :1]
        det = np.linalg.det(A)
        if not (np.all(det > 1e-8) or np.all(det < -1e-8)):
            flips.append(key)
        area = np.abs(det) / 2
        principal = 100 * (np.linalg.svd(np.linalg.solve(A, B), compute_uv=False) - 1)
        err = np.abs(principal).max(axis=1)
        def sides(t):
            return np.linalg.norm(t - np.roll(t, 1, axis=1), axis=2)
        edge = 100 * np.abs(sides(uv) / sides(xyz) - 1)
        max_edge = max(max_edge, edge.max())
        errors.append(err)
        areas.append(area)
        if err.max() > 2:
            i = int(np.argmax(err))
            results.append(dict(id=key, material=p['material'], max_abs_pct=err[i],
                                principal_pct=principal[i].tolist(), area_mm2=area[i],
                                uv_condition=np.linalg.cond(A[i]),
                                xyz_centroid_mm=xyz[i].mean(axis=0).tolist(),
                                max_edge_pct_panel=edge.max(), triangle_index=i))
    results.sort(key=lambda q: -q['max_abs_pct'])
    areas = np.concatenate(areas)
    errors_flat = np.concatenate(errors)
    stats = []
    for limit in (2, 5, 10):
        mask = errors_flat > limit
        stats.append(dict(abs_pct_above=limit, triangles=int(mask.sum()),
                          panels=sum(bool(np.any(e > limit)) for e in errors),
                          flat_area_m2=areas[mask].sum() / 1e6,
                          pct_of_grid_area=areas[mask].sum() / areas.sum() * 100))
    return dict(grid_panels=len(errors), triangles=len(errors_flat),
                flat_area_m2=areas.sum() / 1e6, inverted_or_degenerate=flips,
                solver_not_converged=unconfirmed, max_edge_xyz_to_uv_pct=max_edge,
                principal_uv_to_xyz=stats, flagged_panels=results,
                note='Geometric distortion of linear triangles. Not a fabric stress or strain prediction. '
                     'Check thin triangles first and review the full panel area before resizing.')


def read_dxf(path):
    """Only the ASCII ENTITIES subset used in R09, including closed LWPOLYLINEs."""
    rows = path.read_text(encoding='utf-8').splitlines()
    if rows[rows.index('$INSUNITS') + 2].strip() != '4':
        raise ValueError(f'Expected millimetres in {path.name}')
    i = rows.index('ENTITIES') + 1
    entities = defaultdict(list)
    while rows[i+1] != 'ENDSEC':
        if int(rows[i]) != 0:
            raise ValueError(path.name)
        kind = rows[i+1]
        i += 2
        tags = defaultdict(list)
        while int(rows[i]):
            tags[int(rows[i])].append(rows[i+1])
            i += 2
        layer = tags[8][0]
        if kind == 'LWPOLYLINE' and int(tags[70][0]) & 1 == 0:
            raise ValueError(f'Open contour in {path.name}')
        pts = np.asarray([tags[10], tags[20]], dtype=float).T
        entities[layer, kind].append(pts)
    return entities


def exports(pieces):
    bad, narrow = [], []
    attachments, notches, folds = 0, 0, 0
    with (PAT / 'cut_list.csv').open(encoding='utf-8-sig', newline='') as f:
        cut_list = {r['id']: r for r in csv.DictReader(f)}
    for key, p in pieces.items():
        entities = read_dxf(PAT / 'dxf' / (key + '.dxf'))
        row = cut_list[key]
        sew, cut = np.asarray(p['sew_outline_mm']), np.asarray(p['cut_outline_mm'])
        marks = np.array([n['uv_mm'] for n in p['notches']]).reshape(-1, 2)
        circles = np.asarray(entities['NOTCH', 'CIRCLE']).reshape(-1, 2)
        notches += len(circles)
        attachments += sum(len(v) for (layer, _), v in entities.items() if layer == 'ATTACHMENT')
        folds += sum(len(v) for (layer, _), v in entities.items() if layer == 'FOLD')
        if not (np.array_equal(entities['SEW', 'LWPOLYLINE'], [sew]) and
                np.array_equal(entities['CUT', 'LWPOLYLINE'], [cut]) and
                np.array_equal(circles, marks) and
                row['material'] == p['material'] and int(row['quantity']) == p['quantity'] and
                float(row['seam_mm']) == p['seam_allowance_mm'] and
                np.allclose(np.ptp(cut, axis=0), [float(row['x_length_mm']), float(row['y_width_mm'])])):
            bad.append(key)
        if min(np.ptp(sew, axis=0)) < 20 and p['material'] not in ('webbing', 'technical', 'insulation'):
            narrow.append((key, float(min(np.ptp(sew, axis=0)))))
    return dict(dxf_checked=len(pieces), csv_rows=len(cut_list), inconsistent=bad,
                dxf_notches=notches, dxf_attachment_entities=attachments, dxf_fold_entities=folds,
                attachment_panels=sum('attachment' in (p['edge_modes'] or []) for p in pieces.values()),
                attachment_marks=sum(len(p['attachment_marks']) for p in pieces.values()),
                narrow_under_20_mm=len(narrow), narrowest_mm=min(t for k, t in narrow),
                narrowest_ids=[k for k, t in narrow if math.isclose(t, min(h for _, h in narrow))])


def seam_audit(pieces):
    segments = read(PAT / 'seam_segments.json')
    chains = read(PAT / 'seam_chains.json')
    ops = read(PAT / 'edge_operations.json')
    declared = Counter((e['panel'], e['edge']) for e in ops)
    lengths, gaps = {}, []
    offsets = []
    for s in segments:
        if len(s['members']) != 2:
            raise ValueError('Unpaired segment ' + s['id'])
        edge = {}
        for m in s['members']:
            key, i = m['panel'], m['index']
            p = pieces[key]
            declared[key, i] += 1
            j = (i + 1) % len(p['sew_outline_mm'])
            edge[key] = math.dist(p['sew_outline_mm'][i], p['sew_outline_mm'][j])
            ends = [p['xyz_border_mm'][i], p['xyz_border_mm'][j]]
            offsets.append(min(max(math.dist(a, b) for a, b in zip(ends, target))
                               for target in (s['source_segment_mm'], s['source_segment_mm'][::-1])))
        lengths[s['id']] = edge
        gaps.append(max(edge.values()) - min(edge.values()))
    expected = Counter((k, i) for k, p in pieces.items() for i in range(len(p['sew_outline_mm'])))
    outer, mismatches, grouped, total = [], [], Counter(), 0.
    conflicts = []
    original = {s['id']: s for s in segments}
    for chain in chains:
        grouped.update(chain['segments'])
        a, b = [sum(lengths[s][key] for s in chain['segments']) for key in chain['panels']]
        mismatches.append(abs(a-b))
        total += min(a, b)
        if all(pieces[k]['material'] == 'outer' for k in chain['panels']):
            outer.append(min(a, b))
        if chain['operation'] == 'zipper_service' and all(
                original[k]['operation'].startswith('lockstitch') for k in chain['segments']):
            conflicts.append(chain['id'])
    return dict(segments=len(segments), chains=len(chains), free_or_attachment_edges=len(ops),
                declared_exactly_once=expected == declared, all_segments_chained_once=grouped == Counter(lengths.keys()),
                max_source_endpoint_error_mm=max(offsets), max_segment_delta_mm=max(gaps),
                max_chain_delta_mm=max(mismatches), length_shorter_side_m=total / 1000,
                outer_outer_chains=len(outer), outer_outer_m=sum(outer) / 1000,
                zipper_chains_all_segments_marked_lockstitch=conflicts)


def markers(pieces):
    layouts = read(PAT / 'markers.json')
    copies = Counter()
    bad = []
    min_margin, min_separation = math.inf, math.inf
    for material, layout in layouts.items():
        boxes = []
        for item in layout['placements']:
            key = item['id']
            copies[material, key] += 1
            outline = np.asarray(item['outline_mm'])
            if item['rotation_deg'] != 0 or not np.allclose(
                    outline, np.array(pieces[key]['cut_outline_mm']) + item['translation_mm']):
                bad.append(key)
            lo, hi = outline.min(axis=0), outline.max(axis=0)
            min_margin = min(min_margin, min(lo), layout['length_mm'] - hi[0], layout['width_mm'] - hi[1])
            for a, b in boxes:
                min_separation = min(min_separation, max(np.maximum(lo - b, a - hi)))
            boxes.append((lo, hi))
    expected = Counter({(p['material'], k): p['quantity'] for k, p in pieces.items()})
    return dict(copies=sum(copies.values()), correct_counts=copies == expected,
                translation_mismatch=bad, roll_min_margin_mm=min_margin,
                min_separating_axis_gap_mm=min_separation,
                length_m={k: v['length_mm']/1000 for k, v in layouts.items()})


def cross_section(pieces, x, zmin=140.):
    """E01 X-plane cut inside grid triangles, restricted to +Y and above fold."""
    result = []
    for key, p in pieces.items():
        if p['module'] != 'O08_SMOOTH_LOWER':
            continue
        tri3 = triangles(p['grid_mm'])
        tri2 = triangles(p['uv_mm'])
        if not tri3[:, :, 0].min() + 1e-7 < x < tri3[:, :, 0].max() - 1e-7:
            continue
        flat, cad = 0., 0.
        for t in np.concatenate([tri3, tri2], axis=2):
            hits = []
            for a, b in zip(t, np.roll(t, 1, axis=0)):
                # Half-open intervals count an internal grid line exactly once.
                if min(a[0], b[0]) <= x < max(a[0], b[0]):
                    hits.append(a + (b-a)*((x-a[0]) / (b[0]-a[0])))
            if len(hits) != 2:
                continue
            u, v = sorted(hits, key=lambda pt: pt[2])
            if max(u[1], v[1]) <= 0 or v[2] <= zmin:
                continue
            if u[1] < 0 or v[1] < 0:
                raise ValueError('Unexpected centreline crossing')
            if u[2] < zmin:
                u = u + (v-u)*((zmin-u[2]) / (v[2]-u[2]))
            flat += math.dist(u[3:], v[3:])
            cad += math.dist(u[:3], v[:3])
        if cad > 1e-6:
            result.append(dict(id=key, material=p['material'], flat_mm=flat, cad_mm=cad))
    return dict(x_mm=x, z_min_mm=zmin, panels_cut=result,
                outer_flat_mm=sum(t['flat_mm'] for t in result if t['material'] == 'outer'),
                note='Lengths of cut traces through individual layers, not zipper order lengths.')


def stations(pieces, cuts):
    """Common panel ends across the right exterior, lining and insulation."""
    bands = defaultdict(list)
    for key, p in pieces.items():
        if re.match(r'^O08_SMOOTH_LOWER_[OIW]6_', key):
            v = np.asarray(p['grid_mm'])
            if np.min(v[:, :, 1]) <= 0 or np.ptp(v[:, :, 0], axis=1).max() > 1e-7:
                raise ValueError('Expected positive-Y bands with constant-X rows')
            bands[p['material']].append((v[:, :, 0].min(), v[:, :, 0].max()))
    common = []
    for x in sorted({a for a, b in bands['outer']}):
        if all(any(a == x for a, b in spans) and any(b == x for a, b in spans)
               and not any(a < x < b for a, b in spans) for spans in bands.values()):
            common.append(x)
    nearest = []
    for x in cuts:
        candidate = min(common, key=lambda v: abs(v-x))
        other = cross_section(pieces, candidate)['panels_cut']
        nearest.append(dict(original_x_mm=x, candidate_x_mm=candidate, shift_mm=candidate-x,
                            still_cuts=[q['id'] for q in other]))
    return dict(common_side_band_ends_x_mm=common, closest=nearest,
                note='Alternative stations for review only. E01 movement would have to be retested.')


def hardware(pieces):
    ops = read(PAT / 'hardware_operations.json')
    zips, sleeves = [], []
    for op in ops:
        cable = op['type'] == 'cable_channel'
        if not cable and op['type'] != 'zipper':
            continue
        key = op['id'] + ('_SLEEVE' if cable else '_STORM_LAP')
        p = pieces[key]
        cut = np.ptp(p['cut_outline_mm'], axis=0)[1]
        sew = np.ptp(p['sew_outline_mm'], axis=0)[1]
        target = (op['finished_width_mm'] if cable else
                  int(re.search(r'lap folds to (\d+) mm', op['construction']).group(1)))
        row = dict(id=key, cut_mm=cut, sew_mm=sew, seam_allowance_mm=p['seam_allowance_mm'],
                   simple_fold_mm=(cut-2*p['seam_allowance_mm']) / 2, declared_mm=target)
        if cable:
            sleeves.append(row)
        else:
            row['r08_guard_mm'] = op['source']['draft_guard_width_mm']
            zips.append(row)
    ids = [o['id'].lower() for o in ops] + [k.lower() for k in pieces]
    left = next(q for q in read(PAT / 'assembly_modules.json') if q['module'] == 'L08_CONTINUOUS_COVER')
    # Derive the clipping stations from the E01 model, not the drawing annotations.
    model = (ROOT / 'studies/exit_E01/source/exit_model.py').read_text(encoding='utf-8')
    split = model.split('def split_side():')[1].split('def rotx_vertices(')[0]
    planes = re.findall(r'\(\((\d+),(\d+),(\d+)\),\((-?\d+),(-?\d+),(-?\d+)\)\)', split)
    if [p[3:] for p in planes] != [('1','0','0'), ('-1','0','0'), ('0','1','0'), ('0','0','1')]:
        raise ValueError('Recheck E01 split_side clipping convention')
    x1, x2, zmin = float(planes[0][0]), float(planes[1][0]), float(planes[3][2])
    first, last = (cross_section(pieces, x, zmin) for x in (x1, x2))
    return dict(sleeves=sleeves, laps=zips,
                note='Simple half-fold and two 12 mm allowances, no extra turnbacks or material thickness.',
                e01_absent_ids=[k for k in ('Z05a', 'Z05b', 'Z06') if not any(i.startswith(k.lower()) for i in ids)],
                r09_leg_cover_operation=left['operation'],
                z05a=first, z05b=last,
                different_panels_cut=len({q['id'] for sec in (first, last) for q in sec['panels_cut']}),
                alternatives=stations(pieces, [x1, x2]))


def audit():
    rows = read(PAT / 'pieces.json')
    pieces = {p['id']: p for p in rows}
    if len(rows) != len(pieces):
        raise ValueError('Duplicate piece id')
    return dict(inputs=inputs(), patterns=len(pieces), quantity=sum(p['quantity'] for p in rows),
                materials=dict(Counter(p['material'] for p in rows)),
                exports=exports(pieces), markers=markers(pieces), seams=seam_audit(pieces),
                hardware=hardware(pieces), metric=metric(pieces))


if __name__ == '__main__':
    print(json.dumps(audit(), indent=2, ensure_ascii=False, allow_nan=False))
