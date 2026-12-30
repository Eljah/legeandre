"""R10 candidate motion between fixed poses, not a second set of key poses.

The path is diagnostic: feet may slide and hands do not operate fasteners.
It does not enforce dynamic equilibrium, anatomical limits or textile mechanics.
"""
import json
import math
from itertools import combinations

import numpy as np
from scipy.spatial.transform import Rotation

import poses as P


def basis(yaw):
    return Rotation.from_euler('z', yaw, degrees=True).as_matrix()


def candidate(start, end, t):
    a, b = P.joints(start), P.joints(end)

    def mix(u, v):
        return (1.-t)*u+t*v

    hip = mix(a['hip'],b['hip'])
    if end=='kneel':
        # Lift before settling onto the trailing knee. At a given hip and
        # ankle Y, keep the knee centre at least one thigh radius above Z=0.
        # The added lift is zero at both published endpoints.
        hip[2] += 225.*4*t*(1.-t)
    yaw, back = mix(a['yaw'],b['yaw']), mix(a['back'],b['back'])
    R = basis(yaw)
    F,L,Z = R.T
    U, N = R@P.ray(180.-back), R@P.ray(90.-back)
    S = hip + 600*U
    q = dict(hip=hip, shoulder=S, F=F, L=L, U=U, N=N, yaw=yaw, back=back)
    for side in ('-1','1'):
        outward = int(side)*L
        sho, socket = S + 225*outward, hip + 115*outward
        ankle = mix(a['ankle'+side],b['ankle'+side])
        # Carry feet horizontally over the mat lip first, then lower them.
        if (end,side) in [('turn','1'), ('edge','-1')]:
            f = np.clip((ankle[1]-855.)/(b['ankle'+side][1]-855.),0.,1.)
            ankle[2] = (1.-f)*a['ankle'+side][2]+f*P.SOLE
        if end in ('kneel','rise','stand'):
            # The sagittal pole is perpendicular to the hip-ankle vector
            # and preserves the knee branch even as a foot passes behind.
            d = ankle - socket
            pole = F*(-d[2])+Z*(d@F)
        else:
            pole = Z
        knee = P.bend(socket,ankle,P.LEG,P.LEG,pole)
        fa, fb = a['foot'+side], b['foot'+side]
        if fa@fb < -.99:
            # Trailing foot pivots around the outside of the leg.
            foot = fa*math.cos(t*math.pi)+P.X*math.sin(t*math.pi)
        else:
            foot = P.unit(mix(fa,fb))
        # Interpolate wrist offsets in a yaw-following frame. Reconstruct
        # elbows rather than shortening the two arm links.
        def local(p):
            return basis(p['yaw']).T @ (p['wrist'+side]-p['sho'+side])

        def pole_arm(mode):
            if mode=='stand':
                return outward*.8-F
            gain = {'ready':.43, 'kneel':.35, 'rise':.35}.get(mode,.55)
            return outward*gain-Z

        wrist = sho + R @ mix(local(a),local(b))
        if (end,side) in [('turn','1'), ('edge','-1')]:
            # Keep the working hand above the knee during the foot swing.
            wrist[2] += 130.*4*t*(1.-t)
        elbow = P.bend(sho,wrist,P.ARM,P.FOREARM,mix(pole_arm(start),pole_arm(end)))
        hand = P.unit(R@mix(basis(a['yaw']).T@a['handdir'+side],
                            basis(b['yaw']).T@b['handdir'+side]))
        for k,v in dict(hip=socket,knee=knee,ankle=ankle,foot=foot,sho=sho,
                        elbow=elbow,wrist=wrist,handdir=hand).items():
            q[k+side] = v
    return q


def gap(a,b):
    """Any separating plane is sufficient. Fall back to the LP near contact."""
    p = b.mean(0)-a.mean(0)
    for _ in range(8):
        n = P.unit(p)
        i, j = (a@n).argmax(), (b@n).argmin()
        w = b[j]-a[i]
        if w@n > 1e-6:
            return True
        d = w-p
        if d@d < 1e-12 or p@p < 1e-12:
            break
        p += np.clip(-(d@p)/(d@d),0.,1.)*d
    return P.separation(a,b)>1e-6


def validate(steps=20):
    def box(lo, hi):
        return np.asarray(np.meshgrid(*zip(lo,hi))).reshape(3,-1).T

    # The nominal top plane itself is allowed as support.
    blocks = {
        'deck': box([260,-400,0],[2280,400,P.MAT-1e-4]),
        'mat': box([845,400,0],[2205,P.MAT_END,P.MAT-1e-4]),
        'fixed_left_roll_bound': box([845,-381,125],[2205,-215,345]),
    }
    laptop = {n:np.asarray(r['vertices_mm']) for n,r in P.source().items()
              if n.startswith('LAPTOP_') or n.startswith('KEY_')}
    links = P.adjacent()
    modes = list(P.CONFIGS)
    cases = []
    for start,end in zip(modes,modes[1:]):
        record = {}
        reference = {s:dict(P.parts(P.joints(s))) for s in [start,end]}
        min_z, worst, endpoint_error = np.inf, 0., 0.
        failures = {}

        def hit(a,b):
            key = a+' / '+b
            failures.setdefault(key,[]).append(round(float(t),5))

        for t in np.linspace(0.,1.,steps+1):
            q = candidate(start,end,t)
            human = dict(P.parts(q))
            if t in (0.,1.):
                fixed = reference[start if t==0. else end]
                endpoint_error=max(endpoint_error,max(np.abs(v-fixed[n]).max() for n,v in human.items()))
            worst=max(worst,max(abs(np.linalg.norm(q[a+s]-q[b+s])-L)
                      for s in ('1','-1') for a,b,L in [('hip','knee',P.LEG),('knee','ankle',P.LEG),
                                                      ('sho','elbow',P.ARM),('elbow','wrist',P.FOREARM)]))
            env = blocks if start!='work' else {**blocks,**laptop}
            all_parts = {**human,**env}
            bounds={n:(v.min(0),v.max(0)) for n,v in all_parts.items()}

            def test(a,b):
                la,ha=bounds[a]
                lb,hb=bounds[b]
                if (la>hb+1e-6).any() or (lb>ha+1e-6).any():
                    return
                if not gap(all_parts[a],all_parts[b]):
                    hit(a,b)

            for a,b in combinations(human,2):
                if {a,b} not in links:
                    test(a,b)
            for n in human:
                min_z=min(min_z,bounds[n][0][2])
                if bounds[n][0][2] < -1e-6:
                    hit(n,'floor')
                for b in env:
                    test(n,b)
        if worst > 1e-6 or endpoint_error > 1e-5:
            raise ValueError((start,end,worst,endpoint_error))
        record.update(start=start,end=end,endpoint_error_mm=endpoint_error,
                      max_link_error_mm=worst,min_body_z_mm=min_z,unseparated=failures)
        cases.append(record)
    return dict(samples_per_interval=steps+1,distinct_samples=len(cases)*steps+1,
                intervals=cases,
                unseparated_pair_intervals=sum(len(row['unseparated']) for row in cases),
                scope='Diagnostic sampled path. Interpolated pelvis and ankles, two-link IK, '
                'explicit foot lifts at the mat edge. No-slip, force balance, joint limits, '
                'cloth, fasteners and full furniture clearances are not validated. '
                'Tests nonadjacent body envelopes, mat, deck, left roll bounding box and floor. '
                'R08 laptop and keys tested only during arm retraction. A failed separation '
                'needs review. No conclusion about unobserved fractions.')


if __name__ == '__main__':
    print(json.dumps(validate(),indent=2,allow_nan=False))
