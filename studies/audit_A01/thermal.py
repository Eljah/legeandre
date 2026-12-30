#!/usr/bin/env python3
"""A01. Recompute the R08 thermal model and audit its interface with R02.

No firmware, CAD inputs or published data are written. Only host tests run.
Requires numpy and scipy. Optional host tools c++ (C++17) and kicad-cli.
"""
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import math
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

import numpy as np
from scipy.fft import dctn, idctn

REV = Path(__file__).resolve().parents[2] / 'revisions'
R02, R07, R08 = (REV / x for x in ['R02', 'R07', 'R08'])


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


P = read(R08 / 'thermal/assumptions.json')
OLD = read(R07 / 'thermal/assumptions.json')


def envelope():
    # Same 12-panel scope as R08. Do not substitute total cloth area for
    # exposed area or add local receiver demand to this separate air model.
    area = 0.0
    for panel in read(R08 / 'patterns/panel_grids.json'):
        if panel['material'] != 'outer' or not panel['parent'].startswith(('S08', 'L08', 'H08')):
            continue
        g = np.asarray(panel['grid_mm'])
        for a in (g[:-1, :-1], g[1:, 1:]):
            area += np.linalg.norm(np.cross(g[1:, :-1]-a, g[:-1, 1:]-a), axis=2).sum() / 2e6
    limits = P['heating_power_limits_W']
    cap = sum(limits.values())
    published = read(R08 / 'thermal/envelope_sweep.json')
    keys = ['ambient_C', 'R_m2K_W', 'airflow_m3_h', 'laptop_retained_fraction']
    cases = {tuple(v[k] for k in keys): v for v in published}
    seams, surface = P['through_seam_fraction_assumed'], P['surface_R_m2K_W']
    delta, changed, by_t = [], [], {}
    for t in [0, 10, 20]:
        demands = []
        for r, flow, retained in product(P['quilt_R_m2K_W'], P['air_changes_m3_h'], P['retained_air_fraction']):
            row = cases[t, r, flow, retained]
            u = (1-seams)/(r+surface) + seams/(P['through_seam_R_m2K_W']+surface)
            # R08/source/thermal_r08.py:47 uses these two fixed terms.
            g = u*area + 1.30/1.28 + .25 + 1.2*1005*flow/3600
            heat = P['laptop_heat_W']*retained
            q = max(0., (P['envelope_target_C']-t)*g - P['body_sensible_W'] - heat)
            demands.append(q)
            delta.append(abs(row['electric_deficit_W'] - q))
            if row['within_52W_budget'] != (q <= cap):
                changed.append({**{k: row[k] for k in keys}, 'demand_W': q, 'above_limit_W': q-cap})
            if (t, r, flow, retained) == (10, 1.2, 10, .15):
                ref = dict(zip(keys, (t, r, flow, retained)))
                ref.update(laptop_air_W=heat, demand_W=q, above_limit_W=q-cap)
        by_t[t] = dict(n=len(demands), min_W=min(demands), max_W=max(demands),
                       in_budget_R08=sum(int(x <= cap) for x in demands),
                       in_budget_52W=sum(int(x <= 52) for x in demands))
    if len(delta) != len(published) or max(delta) > 1e-7:
        raise ValueError('R08 heat sweep cannot be reproduced')
    return dict(cover_area_m2=area, limits_R07_W=OLD['electrical_max_W'], limits_R08_W=limits,
                sum_R08_W=cap, max_abs_reproduction_error_W=max(delta), n=len(delta),
                by_ambient_C=by_t, reference=ref, changes=changed,
                scope='Optimistic transfer of all available electrical heat into air. No human or fabric validation.')


def receiver_map(length, width, ambient, lining, watts, dx, fixed_edge=False):
    """Neumann finite volumes solved independently via cosine modes."""
    kt = P['inplane_k_times_thickness_W_K']
    inv_back = 1/P['backing_R_m2K_W']

    def axis(size):
        n = round(size/dx)
        step = size/n
        eig = 4*kt*(np.sin(np.pi*np.arange(n)/(2*n))/step)**2
        edge = .02 if fixed_edge else step
        limits = np.linspace(0, size, n+1)
        active = np.diff(np.clip(limits, edge, size-edge))
        return eig, active/active.sum()

    x, mask_x = axis(length)
    y, mask_y = axis(width)
    source = np.outer(mask_y, mask_x)*watts*len(x)*len(y)/(length*width)
    rhs = source + P['assumed_skin_boundary_C']/lining + inv_back*ambient
    eig = inv_back + 1/lining + x[None, :] + y[:, None]
    return idctn(dctn(rhs, norm='ortho') / eig, norm='ortho')


def receivers():
    rows = read(R08 / 'thermal/receiver_cases.json')
    dimensions = {'back': (.5, .42), 'seat': (.365, .42)}
    ref, errors, grids = {}, [], []
    target = P['target_receiver_C']
    for row in rows:
        z = row['zone']
        L, W = dimensions[z]
        ta, lining = row['ambient_C'], row['lining_R_m2K_W']
        # Sum of Neumann Laplacian is zero; integral energy fixes the mean.
        power = L*W*((target-ta)/P['backing_R_m2K_W'] + (target-P['assumed_skin_boundary_C'])/lining)
        power = np.clip(power, 0, P['heating_power_limits_W'][z])
        sim = receiver_map(L, W, ta, lining, power, .02)
        errors.append([abs(power-row['heater_W']), abs(sim.min()-row['min_C']),
                       abs(sim.mean()-row['mean_C']), abs(sim.max()-row['max_C'])])
        if ta == 10 and lining == .35:
            ref[z] = dict(heater_W=power, minimum_C=sim.min(), maximum_C=sim.max())
            if z == 'back':
                for dx in [.04, .02, .01, .005, .0025]:
                    args = (L, W, ta, lining, power, dx)
                    grids.append(dict(grid_mm=1000*dx, one_cell_edge_peak_C=receiver_map(*args).max(),
                                      fixed_20mm_edge_peak_C=receiver_map(*args, fixed_edge=True).max()))
    if np.max(errors) > 1e-7:
        raise ValueError('R08 receiver solution cannot be reproduced')
    return dict(n=len(rows), max_error_W=np.max(errors, axis=0)[0], max_error_C=np.max(np.array(errors)[:, 1:]),
                reference_10C_lining_0_35=ref, back_grid_sensitivity=grids,
                desktop_link_G_W_K=P['passive_laptop_to_body_G_W_K'],
                scope='Fixed skin and ambient boundary. The published unheated edge changes with mesh spacing.')


def electrical():
    with (REV / 'R01/docs/heater_calculation.csv').open(encoding='utf-8-sig') as f:
        loads = list(csv.DictReader(f))
    ohms = [float(z['branch_R_ohm'])/int(z['parallel_branches']) for z in loads]
    for r, row in zip(ohms, loads):
        if not all(math.isclose(x, float(row[key])) for x, key in [
                (r, 'ohms'), (12/r, 'current_A'), (144/r, 'watts'), (13.2**2/r, 'full_power_at_13_2V_W')]):
            raise ValueError('R01 load table inconsistency')
    power = {v: dict(W=sum(v*v/r for r in ohms), A=sum(v/r for r in ohms)) for v in [12, 13.2]}
    area = OLD['wire_count']*math.pi*(OLD['wire_diameter_mm']/2000)**2
    k, length = OLD['k_copper_W_mK'], OLD['length_wire_m']
    return dict(R01_ohm=ohms, R01_full_power=power, R08_heater_resistances_qualified=False,
                R07_ideal_Cu_20K_W=20*k*area/length,
                R07_ideal_Cu_mass_for_20W_at_20K_kg=length**2*OLD['rho_Cu_kg_m3']/k,
                scope='R01 and R07 reference calculations only. R08 has no direct metal link.')


def harness():
    routes = read(R08 / 'harness/routes.json')
    cad = {row['id']: row for row in read(R08 / 'cad/model_R08.json')}
    info = {}
    for r in routes:
        name = r['id']
        points = np.array(r['points_mm'])
        if not np.allclose(cad[name]['polyline_mm'], points, atol=1e-8, rtol=0):
            raise ValueError(name+' CAD / harness mismatch')
        length = np.linalg.norm(np.diff(points, axis=0), axis=1).sum()
        extra = r['cut_length_mm'] - r['centerline_length_mm'] - r['service_allowance_mm'] - 80
        target = 'EH08_BACK_CASSETTE' if 'BACK' in name else 'EH08_SEAT_CASSETTE' if 'SEAT' in name else 'LAPTOP_BASE'
        info[name] = dict(cut_mm=r['cut_length_mm'], cut_rounding_extra_mm=extra,
                          polyline_length_mm=length, curve_length_mm=r['centerline_length_mm'],
                          max_outer_y_mm=points[:, 1].max()+r['diameter_design_mm']/2,
                          target_for_comparison=target,
                          end_to_target_transverse_gap_mm=cad[target]['bounds_mm'][2]-points[-1, 1])
    safety = (R02 / 'electronics/SAFETY_WIRING.md').read_text(encoding='utf-8')
    return dict(routes=info, R02_K1_chain_mentions_Z01='Z01' in safety,
                R08_Z01_route_explicit=any('Z01' in r['id'] for r in routes),
                scope='Nominal static Y distances from cable centerline ends. No ports, jumper leads, '
                      'disconnects, bend certification or dynamic loop simulation inferred.')


PROBE = r"""
#include "ControlCore.hpp"
#include <iostream>
using namespace husky;
int main(){
    Input in;
    Controller ctl;
    if(!ctl.localArm(in,0) || !ctl.start(Mode::WORK,31,in,0)) return 1;
    ctl.step(in,0);
    int active=0;
    for(float duty : ctl.output().duty) if(duty>0) active++;
    std::cout << active << " ";
    for(int v : {37,38,39,40}){
        in.c[0]=in.c[1]=v;
        in.sampledMs+=100;
        ctl.step(in,in.sampledMs);
        std::cout << ctl.output().relay << " ";
    }
    Input missing;
    for(int i=4;i<8;i++) missing.c[i]=NAN;
    Controller two;
    std::cout << two.localArm(missing,0) << " " << two.unsafe(missing,0);
}
"""


def execute(args, cwd, stdin=None):
    return subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True,
                          check=True, timeout=90).stdout.strip()


def controller(tmp):
    if not shutil.which('c++'):
        return {'status': 'skipped, no C++17 compiler'}
    build = ['c++', '-std=c++17', '-I', R02/'firmware/include']
    execute(build + [R02/'firmware/tests/test_core.cpp', '-o', 'native'], tmp)
    native = execute(['./native'], tmp)
    execute(build + ['-x', 'c++', '-', '-o', 'probe'], tmp, PROBE)
    active, *flags, arm, reason = execute(['./probe'], tmp).split()
    return dict(stock_test_result=native.splitlines()[-1], channels_duty_positive_at_25C_target_31C=int(active),
                relay_with_first_pair_at_C=dict(zip(range(37, 41), map(bool, map(int, flags)))),
                R08_candidate_cutoff_C=P['software_cutoff_candidate_C'],
                local_arm_with_last_four_NTC_absent=bool(int(arm)), reason=reason,
                scope='R02 host controller, first pair raised while other pairs stay at 25 C. No physical output.')


BOARDS = ('A1_4zone_power', 'A2_sensor_watchdog')


def raw_board(name):
    """Parse only the generator's fixed orientation, one-wire/label legacy format.

    Recover pin connectivity using positions and actual wire labels, never using
    expected net names printed on symbol pins as evidence for connectivity.
    """
    wd = R02/'electronics'
    graph = read(wd / (name+'_netgraph.json'))['components']
    sch = (wd / (name+'.sch')).read_text(encoding='utf-8')
    lib = (wd / (name+'-cache.lib')).read_text(encoding='utf-8')
    pcb = (wd / (name+'.kicad_pcb')).read_text(encoding='utf-8')
    labels = {(x, y): net for x, y, net in re.findall(r'Text Label (\d+) (\d+) .*\n(.*)', sch)}
    wires = {(int(u), int(v)): labels[x, y]
             for x, y, u, v in re.findall(r'Wire Wire Line\s+(\d+) (\d+) (\d+) (\d+)', sch)}
    nc = {(int(x), int(y)) for x, y in re.findall(r'NoConn ~ (\d+) (\d+)', sch)}
    symbols = dict(re.findall(r'DEF (\S+) .*?\n(.*?)ENDDEF', lib, re.S))
    sch_pins, sch_values = {}, {}
    for block in re.findall(r'\$Comp\n(.*?)\$EndComp', sch, re.S):
        sym, ref = re.search(r'L \S+:(\S+) (\S+)', block).groups()
        x, y = map(int, re.search(r'\nP (\d+) (\d+)', block).groups())
        if '\t1 0 0 -1\n' not in block:
            raise ValueError('unsupported legacy symbol orientation')
        sch_values[ref] = re.search(r'F 1 "([^"]+)"', block).group(1)
        for pin, dx, dy in re.findall(r'^X \S+ (\d+) (-?\d+) (-?\d+)', symbols[sym], re.M):
            pos = (x + int(dx), y - int(dy))
            sch_pins[ref, pin] = 'NC' if pos in nc else wires[pos]

    nets = dict(re.findall(r'^\(net (\d+) "([^"]*)"\)', pcb, re.M))
    pcb_pins, placement = {}, {}
    for block in re.findall(r'^\(footprint .*?^\)$', pcb, re.M | re.S):
        fp, x, y = re.search(r'^\(footprint "([^"]+)".*?\(at (\S+) (\S+)\)', block).groups()
        ref = re.search(r'fp_text reference "([^"]+)"', block).group(1)
        value = re.search(r'fp_text value "([^"]+)"', block).group(1)
        placement[ref] = value, fp, float(x), float(y)
        for pin, index, net in re.findall(r'^\(pad "(\d+)".*\(net (\d+) "([^"]+)"\)', block, re.M):
            if nets[index] != net:
                raise ValueError('PCB net number / name mismatch')
            pcb_pins[ref, pin] = net
    with (wd / (name+'_BOM.csv')).open(encoding='utf-8-sig') as f:
        bom = {r['Reference']: (r['Value/requirement'], r['Footprint'], float(r['X_mm']), float(r['Y_mm']))
               for r in csv.DictReader(f)}
    specs = {c['ref']: (c['value'], c['footprint'], c['x'], c['y']) for c in graph}
    pins = {(c['ref'], p['num']): p['net'] for c in graph for p in c['pads']}
    return dict(components=len(specs), pads=len(pins), labeled_pins=len(wires), nc_pins=len(nc),
                BOM_PCB_graph_match=bom == placement == specs,
                SCH_values_match=sch_values == {ref: row[0] for ref, row in specs.items()},
                PCB_pin_nets_match=pcb_pins == pins,
                SCH_pin_nets_match=sch_pins == {k: 'NC' if v.startswith('NC_') else v for k, v in pins.items()})


def kicad(tmp):
    if not shutil.which('kicad-cli'):
        return {'status': 'skipped, no kicad-cli'}
    # KiCad can create project-local preference files, so run on copies only.
    wd = shutil.copytree(R02/'electronics', tmp/'boards')
    result = dict(version=execute(['kicad-cli', 'version'], wd),
                  scope='Legacy .sch import issues do not imply physical PCB open circuits or validate parity.')
    for name in BOARDS:
        graph = read(wd / (name+'_netgraph.json'))
        item = result[name] = dict(netgraph_components=len(graph['components']))
        for kind, check, ext in [('pcb', 'drc', '.kicad_pcb'), ('sch', 'erc', '.sch')]:
            args = ['kicad-cli', kind, check, '--format', 'json', '-o', name+'.json']
            if check == 'drc':
                args.append('--all-track-errors')
            execute(args + [name+ext], wd)
            report = read(wd / (name+'.json'))
            rows = [r for sheet in report.get('sheets', [report]) for r in sheet['violations']]
            item[check] = Counter(r['severity']+':'+r['type'] for r in rows)
            if check == 'drc':
                item['unconnected_items'] = len(report['unconnected_items'])
        execute(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml',
                 '-o', name+'.xml', name+'.sch'], wd)
        tree = ET.parse(wd / (name+'.xml'))
        item['sch_exported_components'] = len(tree.findall('components/comp'))
        item['sch_exported_nets'] = len(tree.findall('nets/net'))
    return result


if __name__ == '__main__':
    with TemporaryDirectory(prefix='lezhandr-a01-') as td:
        results = dict(envelope=envelope(), receivers=receivers(), electrical=electrical(),
                       harness=harness(), controller=controller(Path(td)),
                       raw_boards={n: raw_board(n) for n in BOARDS}, kicad=kicad(Path(td)))
    print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
