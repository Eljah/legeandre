"""R10 prototype P2. Closed insert covers and external detachable interfaces."""
from collections import defaultdict
from math import ceil, floor
import re

import numpy as np

from geometry import allowance, developed, rim


def distance(a, b):
    return float(np.linalg.norm(np.subtract(a, b)))


def coord(a):
    return tuple(np.round(a, 4))


def mark(part, name, uv, what='ATTACHMENT'):
    part['marks'].append(dict(layer=what, label=name, uv_mm=np.asarray(uv)))


def stroke(part, layer, points):
    part['paths'].append(dict(layer=layer, uv_mm=np.asarray(points)))


def panel(name, material, uv, sa=12., quantity=1, cut=None, parent=None):
    if not re.fullmatch(r'[A-Za-z0-9_.+-]+', name) or int(quantity) != quantity or quantity < 1:
        raise ValueError('Invalid pattern name or quantity: ' + name)
    uv = np.asarray(uv, float)
    if cut is None:
        cut = allowance(uv, sa)
    if np.ptp(cut[:, 1]) > 1470.0001:
        raise ValueError('Across-grain dimension exceeds 1470 mm: ' + name)
    return dict(id=name, parent=parent, material=material, quantity=int(quantity),
                seam_allowance_mm=sa, sew_outline_mm=uv, cut_outline_mm=cut,
                marks=[], paths=[], edges=[], grain='+X', role='shell')


def accessory(parts, name, parent, length, width, material, role, sa=12., fold=False,
              quantity=1, ends=0., stations=None):
    """Length and width are SEW dimensions before folding, never CUT dimensions."""
    if min(length, width) <= 0 or name in parts:
        raise ValueError(name)
    uv = [[0, 0], [length, 0], [length, width], [0, width]]
    part = parts[name] = panel(name, material, uv, sa=sa, quantity=quantity, parent=parent)
    part['role'] = role
    part['edges'] = [role, 'finish_end', role, 'finish_end']
    if fold:
        stroke(part, 'FOLD', [[0, width/2], [length, width/2]])
    if stations is None:
        stations = [0., 1.]
    for i, t in enumerate(stations):
        label = name if name.endswith('_GUIDE') else parent
        if role == 'open_pull':
            label = parent+('.FIX' if i == 0 else '.FREE')
        else:
            label += f'.{i}'
        mark(part, label, [ends + (length-2*ends)*t, 0])
    part['finished_width_mm'] = width/2 if fold else width
    return name


class SewingBook:
    def __init__(self, joins=()):
        self.parts = {}
        self.grid = defaultdict(list)
        self.scales = {}
        self.seams = []
        self.hardware = []
        self.warnings = []
        self.tubes = {}
        self.cap_ports = {}
        self.offsets = {}
        self.sweeps = {}
        self.reserved = defaultdict(set)
        self.busy = set()
        self.cap_refs = defaultdict(list)
        for job in joins:
            for side in ('a', 'b', 'pull_ref'):
                if not job.get(side):
                    continue
                source, ref, *_ = job[side]
                self.busy.add(source)
                if ref.startswith('rail'):
                    self.reserved[source].add(int(ref[4:]))
                if ref.startswith('edge') or ref == 'perimeter':
                    self.cap_refs[source].append(job[side])
        self.lines = defaultdict(list)
        self.counts = defaultdict(int)

    def push(self, p, xyz):
        if p['id'] in self.parts:
            raise ValueError('Duplicate piece ' + p['id'])
        self.parts[p['id']] = p
        p['xyz_border_mm'] = xyz
        p['edges'] = [None] * len(p['sew_outline_mm'])
        if xyz is None:
            p['edges'] = ['unmapped'] * len(p['edges'])
            return
        for i, a in enumerate(xyz):
            b = xyz[(i+1) % len(xyz)]
            if distance(a, b) < 1e-5:
                raise ValueError('Collapsed edge: ' + p['id'])
            key = (p['parent'], tuple(sorted((coord(a), coord(b)))))
            self.lines[key].append((p['id'], i))

    def add(self, rec):
        name = rec['id']
        sa, qty = rec.get('seam_allowance_mm', 12.), rec.get('quantity', 1)
        mat, parent = rec['material'], rec['parent']
        if 'grid_mm' not in rec:
            outline = np.asarray(rec['outline_mm'], float)
            xyz = np.asarray(rec['xyz_border_mm'], float) if 'xyz_border_mm' in rec else None
            p = panel(name, mat, outline, sa, qty, parent=parent)
            if xyz is not None:
                if len(xyz) != len(outline):
                    raise ValueError('Cap vertex count ' + name)
                # A cap must be planar/isometric, including all diagonals.
                from scipy.spatial.distance import pdist
                delta = np.max(np.abs(pdist(outline)-pdist(xyz)))
                if delta > .01:
                    raise ValueError(f'Non-isometric cap {name}: {delta:.3f} mm')
                p['cap_distance_error_mm'] = delta
            self.push(p, xyz)
            self.scales[name] = len(outline)
            return
        g = np.asarray(rec['grid_mm'], float)
        self.sweeps[name] = g
        self.scales[name] = g.shape[:2]
        protected = self.reserved[name]
        if np.allclose(g[:, 0], g[:, -1], rtol=0, atol=1e-5):
            n = g.shape[1]-1
            protected = {i % n for i in protected}
            if 0 in protected:
                # Put the longitudinal opening away from external connectors.
                s = np.r_[0., np.cumsum(np.linalg.norm(np.diff(g[0], axis=0), axis=1))]
                def rank(i):
                    gap = min(min(abs(s[j]-s[i]), s[-1]-abs(s[j]-s[i])) for j in protected)
                    return (min(gap, 90.), -g[0, i, 2])
                k = max(range(n), key=rank)
                self.offsets[name] = k
                g = g[:, (np.arange(n+1)+k) % n]
                protected = {(i-k) % n for i in protected}
            if rec.get('service_zip', True):
                if np.linalg.norm(np.diff(g[:,0], axis=0), axis=1).sum() >= 120:
                    self.tubes[name] = {tuple(sorted((coord(a), coord(b)))) for a,b in zip(g[:-1, 0], g[1:, 0])}
                else:
                    self.cap_ports[parent] = name
        for i, (i0, j0, xyz, uv, stats, cut) in enumerate(developed(g, sa, protected=protected), 1):
            key = name if xyz.shape == g.shape else f'{name}_P{i:02d}'
            border = rim(xyz.shape[:2])
            p = panel(key, mat, uv.reshape(-1, 2)[border], sa, qty, cut, parent)
            p.update(source=name, grid_mm=xyz, uv_mm=uv, metric=stats, first_ij=[i0, j0],
                     profile_offset=self.offsets.get(name, 0))
            self.push(p, xyz.reshape(-1, 3)[border])
            self.grid[name].append(p)

    def uv_edge(self, ref, start):
        key, i = ref
        p = self.parts[key]
        xy = p['sew_outline_mm']
        pair = xy[[i, (i+1) % len(xy)]]
        if coord(p['xyz_border_mm'][i]) != start:
            pair = pair[::-1]
        return p, pair

    def sew(self):
        """Exact matching within one shell only. Keep coincident modules distinct."""
        groups = defaultdict(dict)
        for (parent, edge), refs in self.lines.items():
            if len(refs) != 2:
                for name, i in refs:
                    self.parts[name]['edges'][i] = 'unpaired' if len(refs) == 1 else 'ambiguous'
                continue
            names = tuple(sorted(n for n, _ in refs))
            if self.parts[names[0]]['quantity'] != self.parts[names[1]]['quantity']:
                raise ValueError('Different quantities: ' + str(names))
            source = self.parts[names[0]].get('source')
            port = edge in self.tubes.get(source, ()) and self.parts[names[1]].get('source') == source
            groups[(parent, names, port)][edge] = sorted(refs)
        chosen = {}
        blocked = set()
        for name, refs in self.cap_refs.items():
            if name not in self.parts:
                continue
            xyz = self.parts[name]['xyz_border_mm']
            if xyz is None:
                continue
            s = np.r_[0., np.cumsum(np.linalg.norm(np.roll(xyz,-1,axis=0)-xyz, axis=1))]
            for _,side,*bounds in refs:
                t0,t1 = sorted(bounds or [0,1])
                for i in range(len(xyz)):
                    if (side == f'edge{i}' or (side == 'perimeter'
                            and min(t1*s[-1], s[i+1])-max(t0*s[-1], s[i]) > 1e-6)):
                        blocked.add((name, i))
        for (parent, names, _), pairs in groups.items():
            if parent in self.cap_ports:
                for edge, refs in pairs.items():
                    if any(ref in blocked for ref in refs):
                        continue
                    if distance(*edge) >= 120 and distance(*edge) > chosen.get(parent, (0,))[0]:
                        chosen[parent] = distance(*edge), edge
        for parent in self.cap_ports.keys() - chosen.keys():
            self.warnings.append('No available service opening for ' + parent)
        for (parent, names, port), pairs in groups.items():
            if parent in chosen and chosen[parent][1] in pairs:
                a, b = chosen[parent][1]
                self.chain(parent, names, [(a, b, pairs.pop((a, b)))], True)
            while pairs:
                incidence = defaultdict(list)
                for e in pairs:
                    for point in e:
                        incidence[point].append(e)
                ends = [v for v, ee in incidence.items() if len(ee) == 1]
                a = min(ends or list(incidence))
                block = []
                while True:
                    e = next((e for e in incidence[a] if e in pairs), None)
                    if e is None:
                        break
                    b = e[0] if a != e[0] else e[1]
                    block.append((a, b, pairs.pop(e)))
                    a = b
                self.chain(parent, names, block, port)

    def chain(self, parent, names, block, port):
        key = f'J{len(self.seams)+1:03d}'
        refs, lengths, path = [], [0., 0.], []
        for a, b, members in block:
            xy = []
            for n, item in enumerate(members):
                p, seg = self.uv_edge(item, a)
                p['edges'][item[1]] = key
                xy.append((p, seg))
                lengths[n] += distance(*seg)
            refs.append(dict(a=members[0], b=members[1]))
            path.append((xy, distance(a, b)))
        if abs(lengths[0]-lengths[1]) > 2:
            self.warnings.append('Seam mismatch > 2 mm: ' + key)
        total = sum(d for _, d in path)
        operation = 'sew'
        chain = dict(id=key, parent=parent, panels=names, lengths_mm=lengths,
                     mismatch_mm=abs(lengths[0]-lengths[1]), segments=refs)
        stations = list(np.linspace(0., total, max(2, ceil(total/180)+1)))
        if port and min(lengths) >= 120:
            L = floor((min(lengths)-50)/5)*5
            z = f'SV{len(self.hardware)+1:03d}'
            operation = 'service_zipper'
            # One exclusive chain instruction: no segment-level lockstitch override.
            start, stop = (total-L)/2, (total+L)/2
            chain.update(zipper=z, start_mm=start, stop_mm=stop,
                         closed_ends_mm=[start, total-stop])
            stations = [0., start, stop, total]
            guard = accessory(self.parts, z+'_GUARD', z, L+40, 80, 'lining',
                              'inside_guard', fold=True, ends=20, quantity=self.parts[names[0]]['quantity'])
            self.hardware.append(dict(id=z, type='service_zipper', chain=key, length_mm=L,
                                      parts=[guard], quantity=self.parts[names[0]]['quantity']))
        chain['operation'] = operation
        self.seams.append(chain)
        marks = []
        for n, s in enumerate(stations):
            cum = 0.
            for xy, d in path:
                if s <= cum + d + 1e-6:
                    break
                cum += d
            label = key + '.' + str(n)
            if operation == 'service_zipper' and n in (1, 2):
                label = z + '.' + str(n-1)
            for part, seg in xy:
                mark(part, label, seg[0]+(seg[1]-seg[0])*((s-cum)/d), 'NOTCH')
            marks.append(label)
        chain['labels'] = marks

    def path(self, ref):
        """Unroll an oriented side or internal rail, including split panels."""
        name, side, *bounds = ref
        shape = self.scales[name]
        spans = []
        if isinstance(shape, int):
            part = self.parts[name]
            uv = part['sew_outline_mm']
            if side == 'line':
                pts = np.asarray(bounds, dtype=float)
                if pts.shape != (2, 2) or distance(*pts) < 1e-6:
                    raise ValueError('A line needs two distinct 2D endpoints')
                xyz = part['xyz_border_mm']
                transform = np.linalg.lstsq(np.c_[uv, np.ones(len(uv))], xyz, rcond=None)[0]
                # Ray casting with a separate on-edge check.
                a, b = uv, np.roll(uv, -1, axis=0)
                ab = b-a
                for point in np.linspace(*pts, max(3, ceil(distance(*pts))+1)):
                    t = np.clip(((point-a)*ab).sum(axis=1)/(ab*ab).sum(axis=1), 0., 1.)
                    if np.linalg.norm(a+ab*t[:,None]-point, axis=1).min() < 1e-5:
                        continue
                    cross = (a[:,1] <= point[1]) != (b[:,1] <= point[1])
                    intercept = a[cross,0]+ab[cross,0]*(point[1]-a[cross,1])/ab[cross,1]
                    if not np.count_nonzero(intercept > point[0]) % 2:
                        raise ValueError('Line outside panel '+str(ref))
                return [(part, pts, distance(*pts), np.c_[pts, np.ones(2)] @ transform)]
            for i in range(shape):
                if side in ('perimeter', 'edge'+str(i)):
                    q = uv[[i, (i+1) % shape]]
                    xyz = part['xyz_border_mm']
                    spans.append((part, q, distance(*q), xyz[[i,(i+1)%shape]] if xyz is not None else q))
        else:
            rows, cols = shape
            column = side in ('left', 'right') or side.startswith('rail')
            fixed = (int(side[4:]) if side.startswith('rail') else
                     {'left': 0, 'right': cols-1, 'start': 0, 'end': rows-1}[side])
            offset = self.offsets.get(name, 0)
            if column and offset:
                fixed = (fixed-offset) % (cols-1)
            for step in range((rows if column else cols)-1):
                for part in self.grid[name]:
                    i0, j0 = part['first_ij']
                    uv, xyz = part['uv_mm'], part['grid_mm']
                    r, c = uv.shape[:2]
                    i, j = ((step, fixed) if column else (fixed, (step-offset) % (cols-1)))
                    i, j = i-i0, j-j0
                    di, dj = int(column), int(not column)
                    if 0 <= i < r-di and 0 <= j < c-dj:
                        pair = ([i, i+di], [j, j+dj])
                        spans.append((part, uv[pair], distance(*xyz[pair]), xyz[pair]))
                        break
                else:
                    raise ValueError('Rail not found ' + str(ref))
        if not spans:
            raise ValueError('Missing edge ' + str(ref))
        t0, t1 = bounds or [0., 1.]
        if t1 < t0:
            spans = [(p, xy[::-1], d, v[::-1]) for p, xy, d, v in spans[::-1]]
            t0, t1 = 1-t0, 1-t1
        if not 0 <= t0 < t1 <= 1:
            raise ValueError('Expected a nonempty fraction in [0,1] ' + str(ref))
        full = sum(d for _, _, d, _ in spans)
        out, length = [], 0.
        for p, xy, d, v in spans:
            lo, hi = max(0., t0*full-length), min(d, t1*full-length)
            if hi-lo > 1e-7:
                pts = xy[:1] + (xy[1:]-xy[:1])*np.array([[lo], [hi]])/d
                model = v[:1] + (v[1:]-v[:1])*np.array([[lo], [hi]])/d
                out.append((p, pts, hi-lo, model))
            length += d
        return out

    def trace(self, key, ref, fractions):
        spans = self.path(ref)
        full = sum(d for p, xy, d, v in spans)
        flat = sum(distance(*xy) for p, xy, d, v in spans)
        for p, xy, d, v in spans:
            stroke(p, 'ATTACHMENT', xy)
        points = []
        for i, f in enumerate(fractions):
            offset = f*full
            for p, xy, d, v in spans:
                if offset <= d+1e-6:
                    points.append(v[0]+(v[1]-v[0])*offset/d)
                    mark(p, f'{key}.{i}', xy[0] + (xy[1]-xy[0])*offset/d)
                    break
                offset -= d
        return dict(ref=ref, developed_mm=flat, surface_mm=full, stations_mm=points)

    def facing(self, key, ref, stations):
        """Trace the curved integration line on a flat cap, offset to its inside."""
        spans = self.path(ref)
        p = spans[0][0]
        xy = np.array([spans[0][1][0]] + [pts[1] for _, pts, _, _ in spans])
        d = np.diff(xy, axis=0)
        lengths = np.linalg.norm(d, axis=1)
        t = d/lengths[:, None]
        n = np.column_stack((-t[:, 1], t[:, 0]))
        border = p['sew_outline_mm']
        area2 = np.sum(np.linalg.det(np.stack([border, np.roll(border, -1, axis=0)], axis=1)))
        if area2 < 0:
            n *= -1
        bis = n[:-1]+n[1:]
        offsets = np.vstack((n[0], 2*bis/(bis*bis).sum(axis=1)[:, None], n[-1]))
        name = key+'_FACE_B'
        q = self.parts[name] = panel(name, 'technical', np.vstack((xy, (xy+40*offsets)[::-1])), parent=key)
        q['role'] = 'curved_zipper_facing'
        q['edges'] = ['zipper_facing']*(len(xy)-1) + ['finish_end'] + ['finish_inner']*(len(xy)-1) + ['finish_end']
        arc = np.r_[0., np.cumsum(lengths)]
        for i, s in enumerate(stations):
            mark(q, f'{key}.{i}', [np.interp(s*arc[-1], arc, a) for a in xy.T])
        return name

    def join(self, j):
        key, op = j['id'], j['type']
        refs = [j[s] for s in ('a','b') if s in j]
        L = j.get('length_mm')
        if not L:
            if not refs:
                raise ValueError('Missing length or reference ' + key)
            L = min(sum(d for p, xy, d, _ in self.path(ref)) for ref in refs)
        stations = np.linspace(0, 1, max(2, ceil(L/180)+1)).tolist()
        traces = [self.trace(key, ref, stations) for ref in refs]
        if len(traces) == 2:
            a, b = (np.array(t['stations_mm']) for t in traces)
            if a.shape == b.shape and a.shape[1] == 3:
                gap = float(np.linalg.norm(a-b, axis=1).max())
                j = dict(j, max_station_gap_mm=gap)
                if gap > 2 and not j.get('bridge_gap_mm'):
                    self.warnings.append(f'Mating station gap {gap:.2f} mm at {key}')
        assets = []
        def add(suffix, length, width, material, role, **kwargs):
            assets.append(accessory(self.parts, key+'_'+suffix, key, length, width, material, role, **kwargs))
        if op == 'zipper':
            W = j.get('guard_width_mm', 65)
            for side in 'AB':
                if side == 'B' and 'b' in j and j['b'][1] == 'perimeter':
                    assets.append(self.facing(key, j['b'], stations))
                else:
                    add('FACE_'+side, L, 40, 'technical', 'zipper_facing', stations=stations)
            add('LAP', L+40, 2*W, 'outer', 'storm_lap', fold=True, ends=20, stations=stations)
        elif op == 'release':
            W = j.get('width_mm', 40)
            for side in 'AB':
                add('BASE_'+side, L, W+12, 'technical', 'contact_tape_base', stations=stations)
        elif op in ('keeper', 'hinge'):
            add('BRIDGE', L, 2*j.get('width_mm', 40), 'technical', op, fold=True, stations=stations)
        elif op != 'sew':
            raise ValueError('Unknown attachment ' + op)
        if op in ('zipper', 'release'):
            length = j.get('pull_mm', 90.)
            add('PULL', length, 25, 'webbing', 'open_pull', sa=0., quantity=j.get('sliders', 1))
            if length > 150:
                guide = j.get('pull_sleeve_mm', length-90)
                if j.get('pull_ref'):
                    guide_trace = self.trace(key+'_GUIDE', j['pull_ref'], [0.,1.])
                    guide = j.get('pull_sleeve_mm', guide_trace['developed_mm'])
                    j = dict(j, guide_trace=guide_trace, pull_sleeve_mm=guide)
                    if abs(guide - guide_trace['developed_mm']) > 2:
                        self.warnings.append('Check guide length: ' + key)
                    a, ref = j['a'], j['pull_ref']
                    if a[0] == ref[0] and a[1].startswith('rail') and ref[1].startswith('rail'):
                        g = self.sweeps[a[0]]
                        arclen = np.r_[0., np.cumsum(np.linalg.norm(np.diff(g[0], axis=0), axis=1))]
                        circ = abs(arclen[int(a[1][4:])]-arclen[int(ref[1][4:])])
                        wrap = min(circ, arclen[-1]-circ)
                        j = dict(j, shortest_wrap_mm=wrap, nominal_free_mm=length-guide-wrap)
                        if length < guide+wrap+j.get('min_tail_mm', 50):
                            self.warnings.append('Pull too short after wrap: ' + key)
                else:
                    self.warnings.append('Guide attachment not located: ' + key)
                if length < guide+90:
                    self.warnings.append('Pull has less than 90 mm outside guide: ' + key)
                add('GUIDE', guide, 70, 'technical', 'tube_sew_long_edges', fold=True)
        if len(refs) < 2:
            self.warnings.append('Missing mate for ' + key)
        if op in ('zipper','release','sew','hinge') and any(abs(t['developed_mm']-L)>2 for t in traces):
            self.warnings.append('Check attachment ease at ' + key)
        self.hardware.append(dict(**{**j, 'length_mm': L}, traces=traces,
                                  station_fractions=stations, parts=assets))

    def route(self, r):
        key, L = r['id'], r.get('sleeve_length_mm', 0.)
        out = dict(r, type='external_only', parts=[])
        if L > 0:
            W = r.get('sleeve_width_mm', 23.)
            sections=[(key+'_SLEEVE',L)]
            if key=='W07_Z01_INTERLOCK':
                pts=np.asarray(r['points_mm'])
                idx=np.where(np.all(pts==[1035,394,258],axis=1))[0].item()
                spans=[np.linalg.norm(np.diff(p,axis=0),axis=1).sum() for p in (pts[:idx+1],pts[idx:])]
                sections=[(key+'_SLEEVE'+suffix,5*ceil(d/5)) for d,suffix in zip(spans,['','_R'])]
                out['root_split_mm']=spans
            assets=[accessory(self.parts, name, key, length, 2*W, 'technical',
                             'tube_sew_long_edges', fold=True) for name,length in sections]
            out.update(type='sleeve', finished_width_mm=W, parts=assets)
            if 'a' in r:
                out['trace'] = self.trace(key, r['a'], [0., 1.])
        self.hardware.append(out)
