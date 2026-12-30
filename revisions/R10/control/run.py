#!/usr/bin/env python3
"""R10. Reproducible two-zone bench and conditional thermal sensitivity study.

Arguments are areas, not paths to a previous generated result. No hardware drivers.
"""
import argparse
import csv
from functools import lru_cache
from itertools import product, combinations
import json
from math import isclose, isfinite
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from scipy.fft import dctn, idctn
from scipy.optimize import brentq

ROOT = Path(__file__).resolve().parent
DESIGN = json.loads((ROOT / 'design.json').read_text(encoding='utf-8'))
ZONES, P, C = DESIGN['channels'], DESIGN['thermal'], DESIGN['controller']
BUDGET = sum(zone['limit_W'] for zone in ZONES.values())
MAT_AREA = sum(zone['L_m']*zone['W_m'] for zone in ZONES.values())
CHECKS = {}


def check(key, ok):
    if not ok:
        raise ValueError(f'R10 verification failed: {key}')
    CHECKS[key] = True


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def table(path, rows):
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def control(out):
    # Do not fall back to archived binaries. The source level is Java 17.
    with TemporaryDirectory(prefix='r10-java-') as build:
        compiler = ['javac'] if shutil.which('javac') else ['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main']
        subprocess.run([*compiler, '-source', '17', '-target', '17', '-Xlint:-options',
                        '-encoding', 'UTF-8', '-d', build, ROOT/'Bench.java', ROOT/'BenchTest.java'],
                       cwd=build, check=True, timeout=120)
        output = subprocess.check_output(['java', '-cp', build, 'r10.BenchTest', out/'coupled.csv'],
                                         cwd=build, text=True, timeout=90)
    (out/'bench.txt').write_text(output, encoding='utf-8')
    lines = output.splitlines()
    model = lines[0].split()
    expected = [20, C['target_C'], C['trip_C'], C['proportional_per_K'], C['nominal_supply_V'],
                C['link_ms'], C['max_sample_age_ms'], C['watchdog_ms'], C['work_ms'], C['preheat_ms']]
    check('controller_model_constants', list(map(float, model[1:-1])) == expected)
    check('cutout_contacts', model[-1].split(',') == DESIGN['cutout_contacts'])
    count = sum(x.startswith('PASS ') for x in lines)
    check('java_bench', lines[-1] == f'TOTAL {count} PASS' and count >= 98)
    check('two_zones_only', list(ZONES) == ['back', 'seat'] and
          all(z['limit_W'] == expected[0] for z in ZONES.values()))
    routes = DESIGN['routes']
    check('seven_distinct_routes', len(routes) == 7 and len(routes['W07_Z01_INTERLOCK']) == 4 and
          all(len(routes[z[key]]) == 4 for z in ZONES.values() for key in ('power', 'ntc')))
    check('offline_only', DESIGN['mode']=='SIMULATION_ONLY' and not DESIGN['physical_outputs']
          and not DESIGN['hardware_qualified'] and C['sleep_W']==0 and P['direct_laptop_link_W_K']==0)
    timings = {line.split('_ms_')[0][10:]: int(line.split('_ms_')[1])
               for line in lines if line.startswith('PASS link_') and '_ms_' in line}
    _, dt_min, dt_max = next(line for line in lines if line.startswith('TIMING ')).split()
    _, climate_cases, climate_delta = next(line for line in lines if line.startswith('COUPLED ')).split()
    check('client_regulator_thermal_agreement', int(climate_cases)==729 and float(climate_delta)<1e-8)
    return dict(tests_passed=count, link_stop_observed_ms=timings,
                link_sweep_from_confirmed_frame_ms=[int(dt_min),int(dt_max)],
                java_case_count=int(climate_cases), max_java_case_error_W=float(climate_delta),
                two_simulated_zones=True, physical_outputs=False, legacy_HW_compatible=False)


def segment_distance(a, b, c, d):
    # Minimum over the four edges of the parameter square and its interior.
    u, v = b-a, d-c
    def edge(x, origin, delta):
        t = np.clip((x-origin)@delta/(delta@delta),0,1)
        return np.linalg.norm(x-origin-t*delta)
    candidates = [edge(a,c,v),edge(b,c,v),edge(c,a,u),edge(d,a,u)]
    params, *_ = np.linalg.lstsq(np.column_stack([u,-v]), c-a, rcond=None)
    if np.all((params>=0)&(params<=1)):
        candidates.append(np.linalg.norm(a+params[0]*u-c-params[1]*v))
    return float(min(candidates))


def routes(path):
    if path is None:
        return {'checked': False, 'reason': 'No route file supplied'}
    rows = json.loads(path.read_text(encoding='utf-8'))
    items = {r['id']: r for r in rows}
    check('exact_route_set', len(rows)==len(items) and set(items)==set(DESIGN['routes']))
    points = {key:np.asarray(r['points_mm'], dtype=float) for key,r in items.items()}
    check('route_source', all(r['source']=='J10_EXTERNAL' for r in rows))
    check('route_lengths', all(v.ndim==2 and v.shape[1]==3 and len(v)>1 and np.isfinite(v).all()
          and isclose(np.linalg.norm(np.diff(v, axis=0), axis=1).sum(), items[name]['length_mm'], abs_tol=.001)
          for name,v in points.items()))
    loop = 'W07_Z01_INTERLOCK'
    check('left_power_and_data', all(v[:,1].max()<0 for key,v in points.items() if key!=loop))
    check('right_interlock', items[loop]['end']=='Z01' and points[loop][0,1]<0<points[loop][-1,1]
          and 'Z01' in DESIGN['cutout_contacts'])
    check('desk_disconnects', all(items[key]['disconnect']=='left plug'
                                  for key in ('W01_POWER_TO_DESK','W02_USB_DATA')))
    check('mat_destinations', all(items[z[field]]['end']==z['envelope']
                                 for z in ZONES.values() for field in ('power','ntc')))
    check('nonzero_wire_segments', all(np.linalg.norm(np.diff(p,axis=0),axis=1).min()>0
                                       for p in points.values()))
    closest, warnings = [], []
    for i,j in combinations(points,2):
        p,q = points[i],points[j]
        gap = min(segment_distance(a,b,c,d) for a,b in zip(p,p[1:]) for c,d in zip(q,q[1:]))
        closest.append((gap,i,j))
        if gap < (items[i]['sleeve_width_mm']+items[j]['sleeve_width_mm'])/2:
            warnings.append(dict(pair=[i,j], distance_mm=gap))
    distance, a, b = min(closest)
    return dict(checked=True, routes=len(items), Z01_loop_mm=items[loop]['length_mm'],
                closest_axes_mm=distance, closest_pair=[a,b], check_sleeve_orientation=warnings,
                scope='Static axes, nominal lengths and named endpoints, no physical continuity test.')


def loss(upper_area, base_area, quilt, flow):
    fraction = P['seam_fraction']
    u = (1-fraction)/(quilt+P['surface_R']) + fraction/(P['seam_R']+P['surface_R'])
    return (upper_area*u + base_area/P['base_R'] + P['other_W_K']
            + P['air_density_kg_m3']*P['cp_air_J_kgK']*flow/3600)


def air(upper, base, outside, quilt, flow, retained):
    # Optimistic screening bound only. It does not include the receiver model.
    g = loss(upper, base, quilt, flow)
    q_laptop = retained*P['laptop_W']
    demand = max(0, g*(P['air_target_C']-outside) - P['body_sensible_W'] - q_laptop)
    return dict(outside_C=outside, quilt_R=quilt, flow_m3_h=flow, laptop_retained=retained,
                laptop_air_W=q_laptop, air_target_C=P['air_target_C'], G_W_K=g, demand_W=demand,
                shortfall_W=max(0, demand-BUDGET), within_ideal_budget=demand<=BUDGET)


@lru_cache(None)
def response(zone, lining, exposed, dx):
    """Unit-W spatial response on an insulated-edge cell-centred rectangle."""
    z = ZONES[zone]
    edge = P['unheated_strip_m']
    def axis(length):
        n = round(length/dx)
        spacing = length/n
        limits = np.linspace(0, length, n+1)
        occupied = np.diff(np.clip(limits, edge, length-edge))
        scale = np.sin(np.pi*np.arange(n)/(2*n))/spacing
        return occupied, 4*P['k_times_thickness_W_K']*scale**2, spacing

    x, ex, hx = axis(z['L_m'])
    y, ey, hy = axis(z['W_m'])
    active = np.outer(y, x)
    area = (z['L_m']-2*edge)*(z['W_m']-2*edge)
    if not isclose(active.sum(), area, abs_tol=1e-13):
        raise ValueError('Grid changed effective heater area')
    source = active / (area * hx * hy)
    surface_g = (1-exposed)/lining + 1/P['mat_back_R'] + exposed/P['mat_air_R']
    gains = idctn(dctn(source, norm='ortho')/(surface_g + ex[None, :] + ey[:, None]), norm='ortho')
    if not isclose(gains.mean()*surface_g*z['L_m']*z['W_m'], 1., abs_tol=1e-11):
        raise ValueError('Unit source energy mismatch')
    return dict(peak=float(gains.max()), low=float(gains.min()), mean=float(gains.mean()), area=area)


def mat(zone, outside, lining, exposed=0, air_C=0, dx=P['dx_m'], regulating=False):
    """Mean target for A01 comparison, or ideal P regulation of the hotter sample.

    In the latter sensitivity case one NTC is assumed to see the hottest cell.
    This is an ideal placement, not a guarantee about actual sensor locations.
    """
    z = ZONES[zone]
    area = z['L_m']*z['W_m']
    r = response(zone, lining, exposed, dx)
    body_g = (1-exposed)*area/lining
    backing_g = area/P['mat_back_R']
    air_g = exposed*area/P['mat_air_R']
    baseline = ((body_g*P['skin_boundary_C'] + backing_g*outside + air_g*air_C)
                / (body_g + backing_g + air_g))
    if regulating:
        gain = z['limit_W']*C['proportional_per_K']
        watts = gain*(C['target_C']-baseline)/(1+gain*r['peak'])
    else:
        watts = (C['target_C']-baseline)/r['mean']
    watts = max(0., min(watts, z['limit_W']))
    mean = baseline+watts*r['mean']
    q_skin = body_g*(P['skin_boundary_C']-mean)
    q_air = air_g*(mean-air_C)
    q_back = backing_g*(mean-outside)
    residual = watts + q_skin - q_air - q_back
    return dict(zone=zone, outside_C=outside, lining_R=lining, grid_mm=dx*1000, active_m2=r['area'],
                heater_W=watts, mean_C=mean, peak_C=baseline+watts*r['peak'], min_C=baseline+watts*r['low'],
                skin_to_mat_W=q_skin, mat_to_air_W=q_air, mat_to_outside_W=q_back, residual_W=residual)


def coupled(upper, base, outside, quilt, flow, retained, lining, exposed):
    # One shared 55 W sensible budget and one set of outward paths.
    # Equivalent mat area replaces part of the backing in this sensitivity case.
    g = loss(upper, base-MAT_AREA, quilt, flow)
    laptop = retained*P['laptop_W']

    def state(ta):
        zones = [mat(z, outside, lining, exposed, ta, regulating=True) for z in ZONES]
        to_mats = sum(max(0, z['skin_to_mat_W']) for z in zones)
        body_air = P['body_sensible_W']-to_mats
        mat_air = sum(z['mat_to_air_W'] for z in zones)
        return body_air + laptop + mat_air - g*(ta-outside), zones, body_air, mat_air

    t = brentq(lambda temp: state(temp)[0], outside-20, outside+50)
    _, mats, body_air, mat_air = state(t)
    watts = sum(z['heater_W'] for z in mats)
    reverse = sum(max(0, -z['skin_to_mat_W']) for z in mats)
    exits = sum(z['mat_to_outside_W'] for z in mats)+g*(t-outside)
    residual = P['body_sensible_W']+laptop+watts-reverse-exits
    peak = max(z['peak_C'] for z in mats)
    if body_air < 0 or peak >= C['trip_C'] or abs(residual)>1e-7:
        raise ValueError('Coupled case outside the steady-state model')
    return dict(outside_C=outside, quilt_R=quilt, flow_m3_h=flow, laptop_retained=retained, lining_R=lining,
                mat_air_fraction=exposed, estimated_air_C=t, body_to_air_W=body_air, laptop_air_W=laptop,
                mats_to_air_W=mat_air, mats_to_skin_W=reverse, mats_electric_W=watts,
                back_W=mats[0]['heater_W'], seat_W=mats[1]['heater_W'], back_peak_C=mats[0]['peak_C'],
                seat_peak_C=mats[1]['peak_C'], total_outward_W=exits, residual_W=residual)


def thermal(out, upper, base):
    check('finite_positive_areas', isfinite(upper) and upper>0 and isfinite(base) and base>MAT_AREA)
    args = list(product(P['outside_C'], P['quilt_R'], P['ventilation_m3_h'], P['retained_fractions']))
    air_rows = [air(upper, base, *case) for case in args]
    table(out/'air_screen.csv', air_rows)
    compare = [air(3.493038688532758, 1.30, *case) for case in args]
    check('A01_bound_40W', sum(r['within_ideal_budget'] for r in compare if r['outside_C']==10)==7
          and isclose(air(3.493038688532758, 1.30, 10,1.2,10,.15)['shortfall_W'],18.0679012175))
    ref = air(upper,base,10,1.2,10,.15)
    check('area_sensitivity', air(upper*1.10, base,10,1.2,10,.15)['G_W_K']>ref['G_W_K']
          and isclose(air(upper,base+.10,10,1.2,10,.15)['G_W_K']-ref['G_W_K'], .1/P['base_R']))
    rows = [mat(*p) for p in product(ZONES, P['outside_C'], P['lining_R'])]
    table(out/'isolated_mats.csv', rows)
    check('isolated_balance', max(abs(r['residual_W']) for r in rows)<1e-8)
    check('A01_isolated_reference', isclose(mat('back',10,.35)['heater_W'],8.60) and
          isclose(mat('seat',10,.35)['heater_W'],6.278))
    grid_rows = []
    for zone in ZONES:
        results = [mat(zone,10,.35,dx=d) for d in (.04,.02,.01,.005,.0025)]
        check('grid_stability_'+zone, abs(results[-1]['peak_C']-results[-2]['peak_C'])<.01
              and len({r['active_m2'] for r in results})==1)
        grid_rows.extend(results)
    table(out/'grid.csv', grid_rows)
    combined = [coupled(upper,base,*case,r,f) for case,r,f in product(args,P['lining_R'],P['mat_air_fractions'])]
    table(out/'coupled.csv', combined)
    check('coupled_budget', max(r['mats_electric_W'] for r in combined)<=BUDGET)
    check('cases', (len(air_rows),len(rows),len(combined))==(81,18,729))
    summary = {}
    for t in P['outside_C']:
        subset = [x for x in air_rows if x['outside_C']==t]
        ctemps = [x['estimated_air_C'] for x in combined if x['outside_C']==t]
        summary[t] = dict(air_cases=len(subset), within_ideal_budget=sum(x['within_ideal_budget'] for x in subset),
                          min_demand_W=min(x['demand_W'] for x in subset), max_demand_W=max(x['demand_W'] for x in subset),
                          coupled_cases=len(ctemps), min_coupled_air_C=min(ctemps), max_coupled_air_C=max(ctemps))
    return dict(upper_area_m2=upper, base_equivalent_area_m2=base, rated_model_budget_W=BUDGET,
                by_outside_C=summary, air_reference=ref,
                isolated_reference={z:mat(z,10,.35) for z in ZONES},
                coupled_reference=coupled(upper,base,10,1.2,10,.15,.35,.15),
                coupled_max_abs_residual_W=max(abs(x['residual_W']) for x in combined),
                scope='Three alternative steady-state calculations. No addition of individual demands. '
                      'No validated thermal rating or real skin temperature.')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path)
    ap.add_argument('--area-m2', type=float, default=P['upper_area_m2'])
    ap.add_argument('--base-area-m2', type=float, default=P['base_equivalent_area_m2'])
    ap.add_argument('--routes-json', type=Path)
    a = ap.parse_args()
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    results = dict(revision='R10', routes=routes(a.routes_json), thermal=thermal(out,a.area_m2,a.base_area_m2),
                   control=control(out), checks=CHECKS,
                   energized_hardware_tested=False, human_testing=False, production_ready=False)
    save(out/'results.json', results)
    print(json.dumps(results, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
