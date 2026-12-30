"""Rebuild the R10 cold prototype into a clean directory outside the source tree."""
import csv, json, hashlib, sys, subprocess
from pathlib import Path
import numpy as np
import interfaces, shell, poses, transitions, model, verify, wires
HERE=Path(__file__).resolve().parent
def call(script,*args):
    subprocess.run([sys.executable,'-B',str(HERE/script),*map(str,args)],check=True)

def read(p):
    return json.loads(p.read_text(encoding='utf8'))

def fit(parts):
    body={row['id']:np.array(row['vertices_mm']) for row in poses.get_poses()['work']}
    hip=body['M_THIGH1']
    right=parts['B10_R'][0].BoundingBox()
    width=right.ylen
    distance=right.ymin-hip[:,1].max()
    head=body['M_HEAD']
    # Use inside roof at the greatest lateral excursion, including segment interpolation.
    arch=next(p for p in shell.plan() if p.key=='H10_ARCH')
    arc=np.array(arch.outline[40:77])
    roof=np.interp(abs(head[:,1]).max(),arc[:,0],arc[:,1])
    # Extra clearance to the right of the 400 mm deck edge in the sampled motion.
    positions=list(poses.CONFIGS)
    samples=[(a,b,t) for a,b in zip(positions,positions[1:]) for t in np.linspace(0,1,61)]
    ymax=max(v[:,1].max() for a,b,t in samples for k,v in poses.parts(transitions.candidate(a,b,t)))
    left=max(-sh.BoundingBox().ymin+model.SLIDE for sh,g in parts.values() if g in model.SLED)
    # A reach bound at the shoulder, no obstacle avoidance and no change of shoulder posture.
    origin=poses.joints('work')['sho1']
    reach={k:float(np.linalg.norm(np.asarray(p)-origin)) for k,p in
           {'K_R':(1108,268,649),'Z01':(1035,298,345),'Z05a':(845,381,262),
            'Z05b':(1035.4,381,262),'W07_release':(1035,394,258),'W07_previous_deck':(1035,394,125)}.items()}
    return dict(roll_width_mm=width,thigh_y_span_mm=np.ptp(hip[:,1]),minimum_lateral_mm=distance,
                above_deck_mm=right.zmax-125,roof_lower_bound_mm=roof-head[:,2].max(),
                reach_mm=reach,upper_arm_and_forearm_mm=poses.ARM+poses.FOREARM,
                panel_y_extents_mm=[-left,ymax],right_of_deck_mm=ymax-400,
                motion_width_mm=left+ymax,base_and_parked_desk_mm=left+710,
                scope='Bounds for one manikin. No head rotation, walls, helper, retained parts or handling room.')
def cuts(out,parts):
    with (out/'inserts.csv').open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.writer(fp)
        w.writerow(['id','axis','depth_mm','end_profile','gross_L_no_compression','excludes_hardware_cavities'])
        for p in shell.plan():
            w.writerow([p.key,'XYZ'[p.axis],p.end-p.start,p.key+'_A',round(parts[p.key][0].Volume()/1e6,3),'no'])
def check(out):
    g=read(out/'geometry.json')
    p=read(out/'P2/results.json')
    m=read(out/'poses.json')
    t=read(out/'transitions.json')
    c=read(out/'control/results.json')
    w=read(out/'wiring.json')
    f=read(out/'fit.json')
    exports=read(out/'cad/exports.json')
    checks={
        'STEP':len(exports)==4 and all(s['valid'] for s in exports) and w['step_valid'],
        'support_contacts':len(g['load_path'])==14 and all(q['dist_mm']<1.e-4 and q['volume_cm3']<1.e-5 for q in g['load_path']+g['surface_contacts']),
        'cloth_equipment':min(q['dist_mm'] for q in g['cloth_equipment'])>1,
        'slide':all(not g[k]['possible_contact'] and g[k]['minimum_bound_mm'][0]>1 for k in ['slide_static','slide_withdrawn']),
        'work_and_exit':len(g['body'])==10 and all(not v['rigid']['possible_contact'] and not v['soft_vertex_hits'] for v in g['body'].values()),
        'profile_triangles':not g['soft_prisms']['possible_contact'],
        'flap':g['flap']['lower_bound_mm']>0 and g['flap']['max_overlap_cm3']<1.e-5,
        'fit':abs(f['roll_width_mm']-166)<.01 and 0<f['minimum_lateral_mm']<25 and f['above_deck_mm']>=200,
        'motion':m['tested_poses']==10 and not m['failures'] and t['distinct_samples']==541 and t['unseparated_pair_intervals']==0,
        'P2':p['dxf_readback']==p['patterns'] and len(p['joint_groups'])==1 and not p['issues'] and not p['unmatched_edges'] and p['max_station_gap_mm']<.01 and p['max_seam_mismatch_mm']<.01 and p['max_principal_pct']<.01,
        'P2_source':p['source_sha256']==hashlib.sha256((out/'panels.json').read_bytes()).hexdigest(),
        'pull_bounds':max(d for k,d in f['reach_mm'].items() if k!='W07_previous_deck')<=f['upper_arm_and_forearm_mm'],
        'split':len(next(r for r in read(out/'P2/hardware.json') if r['id']=='W07_Z01_INTERLOCK')['parts'])==2,
        'routes':w['minimum_axis_spacing_mm']>=23 and len(w['routes'])==7 and not c['routes']['check_sleeve_orientation'],
        'simulation':not c['control']['physical_outputs'] and all(c['checks'].values()) and c['control']['java_case_count']==729,
        'areas':abs(c['thermal']['upper_area_m2']-interfaces.heat_area()['upper_area_m2'])<1.e-8}
    result=dict(revision='R10',verification=checks,production_ready=False,physical_testing=False,assisted_exit_only=True,
                input_sha256={str(q.relative_to(HERE.parent)):hashlib.sha256(q.read_bytes()).hexdigest() for q in
                              (poses.MODEL,model.OLD/'cad/Lezhandr_R08_interior.step')},
                fit=f,pose_samples=t['distinct_samples'],profiles_passed=g['soft_prisms']['pairs'],flap_angles=len(g['flap']['poses']),
                cut_count=p['patterns'],joins=p['external_joins'],step_count=len(exports)+1,
                air_reference=c['thermal']['air_reference'],controller=c['control'])
    model.write(out/'summary.json',result)
    print(json.dumps(result,default=float,ensure_ascii=False),flush=True)
    if not all(checks.values()):raise ValueError([k for k,v in checks.items() if not v])
def build(out):
    out.mkdir(parents=True,exist_ok=True)
    interfaces.save(out)
    parts=model.build()
    print('Loaded assembly',flush=True)
    model.export(parts,out/'cad')
    (out/'meshes.json').write_text(json.dumps(model.assembly_data(parts),separators=(',',':')))
    cuts(out,parts)
    model.write(out/'fit.json',fit(parts))
    model.write(out/'wiring.json',wires.run(parts,out))
    model.write(out/'geometry.json',verify.run(parts))
    model.write(out/'poses.json',poses.validate())
    model.write(out/'transitions.json',transitions.validate(60))
    call('patterns/test_patterns.py')
    call('patterns/run.py',out/'panels.json',out/'P2')
    a=interfaces.heat_area()
    call('control/run.py',out/'control','--area-m2',a['upper_area_m2'],'--base-area-m2',a['base_area_m2'],'--routes-json',out/'routes.json')
    check(out)
if __name__=='__main__':build(Path(sys.argv[1]).resolve())
