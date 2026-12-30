"""Recalculate the audit outside the checkout and test reported observations.
A successful run confirms *reproducibility*, including the recorded failures.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
if not __debug__:
    raise SystemExit('Run without -O, assertions are required')

def check(folder):
    def report(name):
        return json.loads((folder/(name+'.json')).read_text())
    assert report('snapshot')==json.loads((HERE/'results/snapshot.json').read_text())
    s=report('step')
    assert all(min(pair)>1 for pair in s['tray_cantilever_cm3'].values())
    assert min(s['laptop_body_cm3'].values())>90 and s['quilt_torso_cm3']>1000
    assert min(s['cassette_minimum_mm'].values())==14.5
    assert min(t['nominal_clearance_mm'] for t in s['traces'])>30
    assert all(v['LAPTOP_BASE']['gap_mm']>11 for v in report('pose_step').values())
    assert 36<report('rails')['hood_vs_lower_1']['max_same_x_mm']<37
    f=report('fit')
    assert 274<f['section'][0]['body_to_shell_y']<275 and 165<f['thigh_width_y']<167
    assert f['desk_plane']['test_lower_bound_normal_to_beams']>2
    e=report('exit')
    assert e['stored_poses_reproduced']==11 and e['hinge_06']['max_displacement']>114
    assert min(e['feet_07_min_y'].values())>e['original_shell_max_y']
    assert e['pelvis_support_08']['gap_at_hip_xy']>53
    p=report('patterns')
    assert p['exports']['dxf_checked']==655 and not p['exports']['inconsistent']
    assert p['quantity']==p['markers']['copies']==656 and p['markers']['correct_counts']
    assert p['seams']['declared_exactly_once'] and p['seams']['all_segments_chained_once']
    assert p['hardware']['different_panels_cut']==10 and len(p['hardware']['e01_absent_ids'])==3
    assert p['metric']['principal_uv_to_xyz'][0]['panels']==113
    t=report('thermal')
    assert t['envelope']['sum_R08_W']==40 and len(t['envelope']['changes'])==4
    assert [c['in_budget_R08'] for c in t['envelope']['by_ambient_C'].values()]==[0,7,27]
    assert t['receivers']['n']==18 and t['receivers']['max_error_C']<1e-6
    assert all(b['PCB_pin_nets_match'] and b['SCH_pin_nets_match'] for b in t['raw_boards'].values())
    assert t['controller']['channels_duty_positive_at_25C_target_31C']==4
    assert (folder/'legacy.txt').read_text()==(HERE/'results/legacy.txt').read_text()
    print('A01 observations reproduced. Physical validation and design acceptance: NO.')

def run(folder):
    folder.mkdir(parents=True,exist_ok=True)
    if folder.resolve().is_relative_to(HERE.parents[1]):
        raise ValueError('Choose an output folder outside the original project')
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2')
    for name,script in [('snapshot','snapshot'),('legacy','check_legacy'),('patterns','patterns'),
                        ('thermal','thermal'),('exit','exit_check'),('fit','fit'),('rails','rails'),
                        ('pose_step','pose_step'),('step','step_check')]:
        print('Run',script,flush=True)
        argv=['bash',HERE/'check_legacy.sh'] if name=='legacy' else [sys.executable,HERE/(script+'.py')]
        with (folder/(name+('.txt' if name=='legacy' else '.json'))).open('w') as out:
            subprocess.run(argv,check=True,stdout=out,env=env,cwd=HERE)
    check(folder)
if __name__=='__main__':
    if len(sys.argv)==2:
        run(Path(sys.argv[1]))
    else:
        with tempfile.TemporaryDirectory() as d:
            run(Path(d))
