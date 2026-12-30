"""R10 exit study, in millimetres. X towards the feet, Y towards the right.

Rigid R08 body meshes, two-link inverse kinematics and explicit support planes.
This is a set of key poses, not a strength, balance or human trials model.
Running this module writes only a JSON check summary on stdout.
"""
import json
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.spatial.transform import Rotation

MODEL = Path(__file__).resolve().parents[1] / 'R08/cad/model_R08.json'
X, Y, Z = np.eye(3)
H0 = np.array([1050., 0., 230.])
MAT, MAT_END = 125., 710.
LEG = 490.
ARM = np.hypot(330., 20.)
FOREARM = 285.
SOLE = 60.


def ray(degrees):
    a = np.deg2rad(degrees)
    return X * np.cos(a) + Z * np.sin(a)


def unit(v):
    return v/np.linalg.norm(v)


U0 = ray(125.)
N0 = ray(35.)
S0 = H0 + 600*U0
E0 = S0 + 330*ray(-60)
W0 = E0 + np.sqrt(FOREARM**2-90**2)*ray(16)
K0 = H0 + LEG*ray(5)
A0 = K0 + LEG*ray(-8)

# Pelvis centre, yaw to the right, back angle from the horizontal.
CONFIGS = {
    'work': (H0, 0., 55.),
    'ready': (H0, 0., 55.),
    'release': ([1080., 32., 230.], 7., 70.),
    'turn': ([1140., 175., 230.], 24., 78.),
    'second': ([1150., 360., 230.], 48., 82.),
    'edge': ([1125., 575., 230.], 90., 87.),
    'brace': ([1125., 575., 230.], 90., 91.),
    'kneel': ([1125., 1540., 552.], 90., 109.),
    'rise': ([1125., 1690., 815.], 90., 100.),
    'stand': ([1125., 1700., 1025.], 90., 90.),
}

# Left and right ankle locations. Blend both left foot on the cushion until turn.
ANKLES = {
    'release': ([2015., -85., MAT+SOLE], [1975., 360., 255.]),
    'turn': ([2030., 110., MAT+SOLE], [1595., 1000., SOLE]),
    'second': ([2030., 660., 230.], [1295., 1250., SOLE]),
    'edge': ([1240., 1350., SOLE], [1010., 1350., SOLE]),
    'brace': ([1240., 1220., SOLE], [1010., 1230., SOLE]),
    'kneel': (None, [1010., 1930., SOLE]),
    'rise': ([1240., 1170., SOLE], [1010., 1930., SOLE]),
    'stand': ([1240., 1745., SOLE], [1010., 1745., SOLE]),
}


@lru_cache(None)
def source():
    rows = json.loads(MODEL.read_text(encoding='utf-8'))
    return {r['id']: r for r in rows if r['group'] in ('human', 'laptop', 'desk')}


def bend(start, end, a, b, pole):
    d = end - start
    length = np.linalg.norm(d)
    if not abs(a-b) < length < a+b:
        raise ValueError(f'Unreachable endpoint {end}, link distance {length}')
    axis = d/length
    normal = unit(pole - axis*np.dot(axis, pole))
    along = (length*length+a*a-b*b)/(2*length)
    return start + axis*along + normal*np.sqrt(a*a - along*along)


def joints(mode):
    centre, yaw, back = CONFIGS[mode]
    hip = np.asarray(centre)
    R = Rotation.from_euler('z', yaw, degrees=True).as_matrix()
    F, L, up = R.T
    U, N = R @ ray(180.-back), R @ ray(90.-back)
    S = hip + 600*U
    q = dict(hip=hip, shoulder=S, F=F, L=L, U=U, N=N, yaw=yaw, back=back)
    for side in (-1, 1):
        outward = L*side
        start = hip + 115*outward
        shoulder = S + 225*outward
        if mode in ('work', 'ready'):
            knee, ankle, foot = K0 + 115*outward, A0 + 115*outward, F
        elif mode == 'kneel' and side == -1:
            dz = hip[2]-83.
            knee = start - F*np.sqrt(LEG**2-dz**2) - Z*dz
            ankle = knee - F*np.sqrt(LEG**2-(83.-SOLE)**2) - Z*(83.-SOLE)
            foot = -F
        else:
            ankle = np.asarray(ANKLES[mode][int(side == 1)])
            direction = unit((ankle-start)*[1., 1., 0.])
            pole = Z + direction*.2 if mode not in ('kneel','rise','stand') else F + Z*.5
            knee = bend(start, ankle, LEG, LEG, pole)
            foot = direction if mode in ('release', 'turn', 'second') else F
        if mode == 'work':
            wrist = np.array([1135., 135.*side, 572.])
            pole, hand = outward*.55-Z, ray(-11.5)
        elif mode == 'ready':
            wrist = np.array([920., 175.*side, 685.])
            pole, hand = outward*.43-Z, unit(F*.2+Z*.9-outward*.5)
        elif mode in ('release', 'turn', 'second', 'edge', 'brace'):
            wrist = hip + F*260 + outward*235 + Z*(440 if mode in ("brace","second") else 330)
            pole, hand = outward*.55-Z, unit(F+.1*Z)
        elif mode in ('kneel', 'rise'):
            wrist = shoulder + 330*F - 375*Z
            pole, hand = outward*.35-Z, unit(F-.3*Z)
        else:
            wrist = shoulder + 125*F + outward*50 - 590*Z
            pole, hand = outward*.8-F, unit(F*.3-Z)
        elbow = bend(shoulder, wrist, ARM, FOREARM, pole)
        for k, v in dict(hip=start, knee=knee, ankle=ankle, foot=foot,
                         sho=shoulder, elbow=elbow, wrist=wrist, handdir=hand).items():
            q[f'{k}{side}'] = v
    return q


def align(a, b):
    u, v = unit(a), unit(b)
    axis = np.cross(u, v)
    if np.linalg.norm(axis) < 1e-10:
        if np.dot(u, v) < 0:
            return Rotation.from_rotvec(np.pi*Z).as_matrix()
        return np.eye(3)
    return Rotation.from_rotvec(unit(axis)*np.arctan2(np.linalg.norm(axis), np.dot(u,v))).as_matrix()


def parts(q):
    pelvis = np.column_stack([q['F'], q['L'], Z])
    torso = np.column_stack([q['N'], q['L'], q['U']]) @ np.column_stack([N0, Y, U0]).T
    transforms = {'M_PELVIS': (H0, q['hip'], pelvis), 'M_TORSO': (H0, q['hip'], torso)}
    for n in ('M_HEAD', 'M_NECK'):
        transforms[n] = S0, q['shoulder'], pelvis
    for side in (-1, 1):
        hip, knee, ankle, shoulder, elbow, wrist, foot, hand = (
            q[f'{name}{side}'] for name in ('hip', 'knee', 'ankle', 'sho', 'elbow', 'wrist', 'foot', 'handdir'))
        h, k, a = (v+115*side*Y for v in (H0, K0, A0))
        s, e, w = S0+225*side*Y, E0+245*side*Y, W0+155*side*Y
        for name, old, new, axis0, axis1 in [
                ('ARM', s, shoulder, e-s, elbow-shoulder),
                ('FOREARM', e, elbow, w-e, wrist-elbow),
                ('HAND', w, wrist, ray(16), hand),
                ('THIGH', h, hip, k-h, knee-hip),
                ('SHIN', k, knee, a-k, ankle-knee),
                ('FOOT', a, ankle, X, foot)]:
            transforms[f'M_{name}{side}'] = old, new, align(axis0, axis1)

    for name, (old, new, R) in transforms.items():
        v = np.asarray(source()[name]['vertices_mm']) - old
        if name == 'M_TORSO':
            # The E01 torso projects 45 mm past the hip joint into both
            # thighs. Give the pelvis ownership of this volume. Blend both
            # shoulders laterally into the unmodified R08 arm sockets.
            d = v @ U0
            v[:, 1] *= np.interp(d, [450.,535.,575.,615.,645.],[1.,1.3,1.78,2.5,3.])
            v += np.outer(np.maximum(0., 330.-d) * (88.+45.)/(330.+45.), U0)
        if name.startswith('M_FOOT'):
            # E01 drew a sole only in renders. Include its 60 mm ankle offset
            # directly in the foot envelope, identically in every state.
            v[v[:, 2] < 0, 2] *= SOLE / abs(v[:, 2].min())
        yield name, v@R.T + new


def rows(mode):
    out = []
    for name, v in parts(joints(mode)):
        bounds = np.column_stack([v.min(0), v.max(0)]).ravel()
        out.append({**source()[name], 'vertices_mm': v.tolist(), 'bounds_mm': bounds.tolist(),
                    'states': [mode], 'note': 'R10 key pose with explicit lower foot envelope'})
    return out


def get_poses():
    return {mode: rows(mode) for mode in CONFIGS}


def separation(u, v):
    """Return a proven separation of convex envelopes, or zero if inconclusive."""
    gap = np.maximum(u.min(0)-v.max(0), v.min(0)-u.max(0))
    if gap.max() > 1.e-6:
        return np.linalg.norm(np.maximum(gap, 0.))
    # Maximise margin for a separating plane with a bounded normal.
    p = (u.mean(0)+v.mean(0))*.5
    vertices = np.vstack([u-p, p-v])
    constraints = np.column_stack([vertices, np.r_[-np.ones(len(u)), np.ones(len(v))],
                                    np.ones(len(vertices))])
    r = linprog([0, 0, 0, 0, -1], A_ub=constraints, b_ub=np.zeros(len(constraints)),
                bounds=[(-1, 1)]*3+[(None, None), (0, None)], method='highs')
    if not r.success:
        raise ValueError(r.message)
    if r.x[-1] < 1.e-6:
        return 0.
    n = unit(r.x[:3])
    return max(0., (v@n).min()-(u@n).max())


def adjacent():
    links = [('M_TORSO','M_PELVIS'), ('M_TORSO','M_NECK'), ('M_NECK','M_HEAD')]
    for side in ('-1', '1'):
        links.extend([('M_TORSO','M_ARM'+side), ('M_ARM'+side,'M_FOREARM'+side),
                      ('M_FOREARM'+side,'M_HAND'+side), ('M_PELVIS','M_THIGH'+side),
                      ('M_THIGH'+side,'M_SHIN'+side), ('M_SHIN'+side,'M_FOOT'+side)])
    return {frozenset(p) for p in links}


def shared_interval(a, b, m):
    """A positive common interval on one vertical ray proves joint continuity.

    Test actual triangles of both parts at identical XY, not their bounding boxes.
    """
    u, v = m[a], m[b]
    lo = np.maximum(u.min(0), v.min(0))[:2]
    hi = np.minimum(u.max(0), v.max(0))[:2]
    if (hi <= lo).any():
        return 0.
    # An asymmetric sampling grid avoids seams and rays through mesh poles.
    xs, ys = np.meshgrid(*[np.linspace(i, j, 11, endpoint=False)+(j-i)*.038
                            for i,j in zip(lo,hi)])

    def chords(name):
        a,b,c = m[name][np.asarray(source()[name]['faces'])].transpose(1,0,2)
        u, v = b-a, c-a
        det = u[:,0]*v[:,1] - u[:,1]*v[:,0]
        i = (abs(det)>1e-8) & (np.maximum.reduce([a[:,0],b[:,0],c[:,0]]) >= lo[0])
        i &= (np.minimum.reduce([a[:,0],b[:,0],c[:,0]]) <= hi[0])
        a,u,v,det = a[i], u[i], v[i], det[i]
        x,y = xs.reshape(-1,1)-a[:,0], ys.reshape(-1,1)-a[:,1]
        t,s = (x*v[:,1]-y*v[:,0])/det, (y*u[:,0]-x*u[:,1])/det
        mask = (t>1e-8) & (s>1e-8) & (t+s<1.-1e-8)
        z = a[:,2]+t*u[:,2]+s*v[:,2]
        return (np.where(mask,z,np.inf).min(1,initial=np.inf),
                np.where(mask,z,-np.inf).max(1,initial=-np.inf), mask.sum(1)==2)

    l1,h1,c1 = chords(a)
    l2,h2,c2 = chords(b)
    common = np.minimum(h1,h2)-np.maximum(l1,l2)
    return common[c1 & c2].max(initial=0.)


def keyboard(m):
    """Bracket mesh-to-box clearance with supporting planes and vertex witnesses."""
    from scipy.optimize import minimize
    keys = {k: np.asarray(r['vertices_mm']) for k,r in source().items() if k.startswith('KEY_')}
    out = {}
    for n in ['M_HAND-1','M_HAND1']:
        v = m[n]
        best_lo = best_hi = np.inf
        for k, u in keys.items():
            lo,hi = u.min(0),u.max(0)
            d = np.linalg.norm(np.maximum(0., np.maximum(lo-v.max(0),v.min(0)-hi)))
            if d > best_hi:
                continue
            delta = v - np.clip(v, lo, hi)
            upper = np.linalg.norm(delta,axis=1).min()
            if upper < best_hi:
                best_hi, nearest = upper,k
            if d > 10.:
                best_lo = min(best_lo,d)
                continue
            # Find the minimum-norm separating normal. Whatever the optimizer
            # status, recompute the separation using all vertices.
            p = (u.mean(0)+v.mean(0))*.5
            A = np.column_stack((np.vstack([v-p,p-u]), np.r_[np.ones(len(v)),-np.ones(len(u))]))
            result = minimize(lambda w:w[:3]@w[:3], np.zeros(4),
                              jac=lambda w:np.r_[2*w[:3],0.], method='SLSQP',
                              constraints=[dict(type='ineq',fun=lambda w:A@w-1,jac=lambda w:A)],
                              options={'ftol':1.e-11})
            direction = unit(result.x[:3])
            gap = (v@direction).min()-(u@direction).max()
            best_lo = min(best_lo,max(d,gap))
        out[n] = dict(upper_witness_key=nearest, clearance_lower_mm=best_lo, clearance_upper_mm=best_hi,
                      evaluated_key_count=len(keys))
    return out


def validate():
    """Recompute checks from emitted rigid geometry. Raise on failed constraints."""
    failures = []
    results = {}
    configs = {}
    links = {tuple(sorted(pair)) for pair in adjacent()}

    def box(lo, hi):
        return np.asarray(np.meshgrid(*zip(lo,hi))).reshape(3,-1).T

    def require(condition, message):
        if not condition:
            failures.append(message)

    # Test open interiors. Touching the top of the deck or mat is intentional.
    limits = {
        'deck': box([260,-400,0],[2280,400,MAT-1.e-4]),
        'mat': box([845,400,0],[2205,MAT_END,MAT-1.e-4]),
        'left_roll_bound': box([845,-381,MAT],[2205,-215,345]),
        'toe_bound': box([2205,-380,MAT],[2280,380,425])
    }
    for mode in CONFIGS:
        q = joints(mode)
        m = dict(parts(q))
        configs[mode] = m
        pairs = {(a,b):separation(m[a],m[b]) for a,b in combinations(m,2)
                 if tuple(sorted([a,b])) not in links}
        for pair,gap in pairs.items():
            require(gap>1.e-6, f'{mode} non-adjacent {pair}')
        welds = {(a,b):shared_interval(a,b,m) for a,b in sorted(links)}
        for pair,depth in welds.items():
            require(depth>1.e-6, f'{mode} disconnected {pair}')
        for name,block in limits.items():
            for n,v in m.items():
                require(separation(v,block)>1.e-6, f'{mode} {n} intersects {name}')
        zmin = min(v[:,2].min() for v in m.values())
        require(zmin>=-1e-6, f'{mode} floor')
        errors = [abs(np.linalg.norm(q[a+s]-q[b+s])-L)
                  for s in ('1','-1') for a,b,L in [('hip','knee',LEG),('knee','ankle',LEG),
                                                   ('sho','elbow',ARM),('elbow','wrist',FOREARM)]]
        require(max(errors)<1e-6, f'{mode} link length')
        p = m['M_PELVIS']
        bottom = p[p[:,2].argmin()]
        if mode in ('work','ready','release','turn','second','edge','brace'):
            require(abs(bottom[2]-MAT)<1e-6, f'{mode} seat height')
            require(845<=bottom[0]<=2205 and 0<=bottom[1]<=MAT_END, f'{mode} pelvis off deck')
        if mode in ('edge','brace'):
            require(p[:,1].min()>=400 and p[:,1].max()<=MAT_END, f'{mode} unsupported pelvis')
        for side in ('1','-1'):
            foot = m['M_FOOT'+side]
            on_floor = ((mode in ('turn','second') and side=='1')
                        or mode in ('edge','brace','kneel','rise','stand'))
            if on_floor:
                require(foot[:,1].min()>MAT_END and abs(foot[:,2].min())<1e-6,
                        f'{mode} foot {side} not on floor beyond mat')
            if side=='-1' and mode in ('release','turn'):
                require(foot[:,1].max()<400 and abs(foot[:,2].min()-MAT)<1e-6,
                        f'{mode} second foot left deck too soon')
        if mode not in ('work','ready'):
            require(min(v[:,1].min() for v in m.values()) > -480., f'{mode} parked table')
        if mode in ('work','ready'):
            require(min(((v-H0)@N0).min()+121 for v in m.values())>0., f'{mode} back plane')
            require(min(v[:,1].min() for v in m.values())>-450., f'{mode} columns')
        results[mode] = dict(
            pelvis_contact_vertex_xyz=bottom.tolist(),
            feet_yz_bounds={k: [v[:,1:].min(0).tolist(), v[:,1:].max(0).tolist()]
                            for k,v in m.items() if 'FOOT' in k},
            body_z_min=zmin, max_arm_or_leg_length_error=max(errors),
            nonadjacent_pairs=len(pairs), separation_lower_bound=min(pairs.values()),
            connected_joints=len(welds), min_joint_common_chord=min(welds.values()),
            y_max=max(v[:,1].max() for v in m.values()))
    arms = np.vstack([v for n,v in configs['ready'].items() if 'ARM' in n or 'HAND' in n])
    require(arms[:,0].max()<1030 and arms[:,2].min()>345, 'ready arm envelope')
    x_front = max(v[:,0].max() for n,v in configs['ready'].items() if v[:,2].max()>440.)
    require(x_front < 1040., 'ready tray sweep')
    for name,r in source().items():
        if r['group'] == 'human':
            continue
        for part,v in configs['work'].items():
            require(separation(v, np.asarray(r['vertices_mm']))>1.e-6, f'work {name} {part}')
    keyboard_brackets = keyboard(configs['work'])
    for name,k in keyboard_brackets.items():
        require(0<k['clearance_lower_mm']<=k['clearance_upper_mm'], f'{name} keys')
    if failures:
        raise ValueError(failures)
    return {
        'units':'mm', 'poses':results,
        'body_model':'R08 pelvis and 490 mm leg links retained. Lower torso ends 88 mm along spine '
                     'above hip, upper chest widened at shoulders. Ankle-to-sole distance 60 mm '
                     'included in the foot mesh. Same body in all poses.',
        'method':'Non-neighbour pairs separated by bounding boxes or explicit separating planes '
                 'on vertices. Adjacent pairs must share an interior vertical chord through both '
                 'triangle meshes. No balance, anthropometric fit or continuous exit certification.',
        'keyboard_R08':keyboard_brackets, 'ready_arms_max_x':arms[:,0].max(),
        'ready_arms_min_z':arms[:,2].min(), 'ready_max_x_among_parts_reaching_z440':x_front,
        'tested_poses':len(results), 'nonadjacent_checks':sum(s['nonadjacent_pairs'] for s in results.values()),
        'joint_checks':sum(s['connected_joints'] for s in results.values()),
        'failures':failures}


if __name__ == '__main__':
    print(json.dumps(validate(), indent=2, allow_nan=False))
