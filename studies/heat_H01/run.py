"""H01 reproduction and numerical sanity checks. Input R10 remains read-only."""
from pathlib import Path
import csv,sys,json,math,shutil,subprocess,hashlib,tempfile,os
from itertools import product
import numpy as np
from scipy.linalg import expm
from importlib.util import spec_from_file_location,module_from_spec
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]/'revisions/R10'
def load(f):return json.loads(f.read_text(encoding='utf8'))
def save(f,d): f.write_text(json.dumps(d,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8')
def read(f):
    with f.open(encoding='utf8') as s: return list(csv.DictReader(s))
def write(f,rows):
    with f.open('w',encoding='utf8',newline='') as s:
        wr=csv.DictWriter(s,fieldnames=rows[0],lineterminator='\n')
        wr.writeheader();wr.writerows(rows)
def test(ok,why):
    if not ok:raise AssertionError(why)
def contact_loss():
    # Constant bus and full conduction, single series contact, no external losses.
    for v,r in product([10.8,12.,13.2],[0.,.01,.05,.1,.2,.5,1.]):
        i=v/(7.2+r)
        test(abs(i*v-(i*i*r+i*i*7.2))<1.e-8,'Contact balance')
        yield dict(bus_V=v,contact_ohm=r,current_A=i,terminal_W=i*i*r,element_W=i*i*7.2,drop_V=i*r)
def air_estimates():
    spec=spec_from_file_location('r10control',BASE/'control/run.py')
    model=module_from_spec(spec);spec.loader.exec_module(model)
    p=model.P
    # A single shared node with constant body heat from R10. No cassette energy.
    for room,q,flow,f in product((10,20,25),p['quilt_R'],p['ventilation_m3_h'],p['retained_fractions']):
        g=model.loss(p['upper_area_m2'],p['base_equivalent_area_m2'],q,flow)
        laptop=p['laptop_W']*f
        yield dict(ambient_C=room,R=q,flow_m3_h=flow,fraction_retained=f,body_W=p['body_sensible_W'],
                   laptop_W=laptop,delta_laptop_K=laptop/g,air_no_heater_C=room+(p['body_sensible_W']+laptop)/g)
def uniform(zone):
    # Infinite sheet with a uniform 20 W / active area. No side loss at centre.
    a=20/(.1748 if zone=='back' else .1235)
    gi,gb,go=4.,1/.45,10.
    A=np.array([[-(gi+gb)/1500,gi/1500],[gi/800,-(gi+go)/800]])
    b=np.array([(a+20*gb)/1500,33*go/800])
    eq=np.linalg.solve(-A,b)
    return eq+expm(A*1800)@(20-eq)
def spectral_frozen(zone):
    # Independent continuous-time solution of the finite sheet for both NTCs fixed.
    # Neumann finite-volume Laplacian diagonalized by DCT-II. The two temperatures
    # at each spatial mode are coupled by a 2x2 symmetric matrix after scaling.
    from scipy.fft import dctn,idctn
    nx,ny=(100 if zone=='back' else 73),84
    pitch=.005
    def diff(n):return 4*(np.sin(np.pi*np.arange(n)/(2*n))/pitch)**2
    lap=diff(ny)[:,None]+diff(nx)[None,:]
    ch,co=1500.,800.
    src=np.zeros_like(lap);src[4:-4,4:-4]=1
    src*=20/(src.sum()*pitch**2)
    b=np.stack([dctn(src,norm='ortho')/np.sqrt(ch),
                dctn(np.full_like(src,10*(33-20)),norm='ortho')/np.sqrt(co)],axis=-1)
    A=np.empty(lap.shape+(2,2))
    A[:,:,0,0]=-(4+1/.45+.006*lap)/ch
    A[:,:,1,1]=-14/co
    A[:,:,0,1]=A[:,:,1,0]=4/np.sqrt(ch*co)
    lam,v=np.linalg.eigh(A)
    z=np.einsum('...ij,...i->...j',v,b)*np.expm1(lam*1800)/lam
    w=np.einsum('...ij,...j->...i',v,z)
    return np.array([20+idctn(w[:,:,j],norm='ortho').max()/np.sqrt(cap) for j,cap in enumerate((ch,co))])

def verify(out):
    d=load(BASE/'control/design.json')
    c=d['controller']; t=d['thermal']
    test([c[k] for k in ['trip_C','target_C','work_ms','preheat_ms']]==[37,31,1800000,600000],'settings')
    test([t[k] for k in ['unheated_strip_m','mat_back_R','k_times_thickness_W_K','skin_boundary_C']]==[.02,.45,.006,33],'thermal inputs')
    e=load(out/'electrical/electrical.json')
    events=read(out/'electrical/electrical.csv')
    test(len(events)==e['cases']==4416 and e['invariants_passed'],'input matrix')
    off=[r for r in events if float(r['last_back_W'])+float(r['last_seat_W'])==0 and float(r['total_W'])>0]
    test(len(off)==e['cases_nonzero_despite_both_requests_zero']>0,'missed divergence')
    test(any(r['event']=='USER_STOP' and r['K1_welded']=='true' and float(r['total_W'])==24.2 for r in off),'weld')
    contacts=list(contact_loss());write(out/'connector.csv',contacts)
    air=list(air_estimates());write(out/'air_no_heater.csv',air)
    p=load(out/'placement/results.json')
    data=read(out/'transient.csv')
    rows={(v['zone'],v['scenario']):v for v in data}
    test(len(data)==len(rows)==96,'matrix length')
    err=max(abs(float(v['energy_error_J'])) for v in data)
    test(err<=1.e-5,'energy')
    checks={}
    for z in ('back','seat'):
        cfg=d['channels'][z]
        test(cfg['limit_W']==20 and cfg['W_m']==.42 and cfg['L_m']==(.5 if z=='back' else .365),'cassette')
        def r(n,k):return float(rows[z,n][k])
        for (key,name),rec in rows.items():
            if key!=z:continue
            test(all(math.isfinite(float(v)) for k,v in rec.items() if k not in ['zone','mode','cause','scenario']),'finite')
            trace=read(out/'traces'/f'{z}_{name}.csv')
            test(len(trace)==241 and float(trace[-1]['s'])==2400,'duration')
            test(abs(float(trace[-1]['source_energy_Wh'])-r(name,'energy_Wh'))<1e-6,'end energy')
            test(max(float(x['max_H_C']) for x in trace)<=r(name,'peak_H_C')+1.e-6,'sample maximum')
        test(len(p[z]['gap_bounds_mm'])==10 and min(q['lower'] for q in p[z]['gap_bounds_mm'].values())>0,'placement')
        test(abs(r('seam4','patch_center_x_mm')-p[z]['service_over_active']['distance_from_head_edge_mm'])<1e-4,'zip station')
        test(r('reference','cut_s')==1800 and r('preheat','cut_s')==600,'timeouts')
        test(rows[z,'one_frozen']['cause'].startswith('MISMATCH') and r('both_frozen','cut_s')==1800,'frozen pair')
        test(r('both_frozen','energy_Wh')==10 and r('both_frozen','first_H37_s')>0,'common cause')
        test(r('short_weld','cut_s')<0 and r('short_weld_cap5','peak_power_W')==24.2,'power path failure')
        test(0<r('short_weld_guard','cut_s')<1800,'idealized alternate path')
        test(r('short','postcut_rise_O_K')>0,'temperature after isolation')
        test(r('short','postcut_lag_s')>0,'delay after isolation')
        approx=uniform(z)
        exact=spectral_frozen(z)
        point=read(out/'traces'/f'{z}_both_frozen.csv')[180]
        test(float(point['s'])==1800,'DCT comparison time')
        observed=np.array([float(point['max_H_C']),float(point['max_O_C'])])
        delta=np.max(np.abs(observed-exact))
        test(delta<.01 and (exact<=approx).all(),'finite-domain spectral cross-check')
        def diff(suffix):
            return max(abs(r(a,k)-r(b+suffix,k)) for (a,b),k in product(
              [('trapped2','refinement_'),('pressed4','pressed4_')],['peak_H_C','peak_O_C']))
        test(diff('dt')<.2 and diff('dx')<.4,'discretization case')
        checks[z]=dict(uniform_infinite_H_O_C=approx.tolist(),spectral_finite_H_O_C=exact.tolist(),spectral_max_delta_K=float(delta),
                       max_peak_change_125ms_K=diff('dt'),max_peak_change_2_5mm_K=diff('dx'))
    v=rows['seat','pressed4']
    test(float(v['peak_H_C'])>37 and float(v['peak_ntc_C'])<31 and v['cause']=='TIMER','hidden patch')
    test(float(rows['seat','pressed4_center']['peak_H_C'])<float(v['peak_H_C']) and
         float(rows['seat','pressed4_shift']['peak_H_C'])>37,'migrating defect')
    names='reference winter preheat patch2 patch4 pressed4 pressed4_center pressed4_shift pressed4_cap10 pressed4_cap5 seam4 one_frozen both_frozen both_frozen_guard short short_weld short_weld_guard'.split()
    results={z:{n:{k:round(rval,4) for k in ['peak_H_C','peak_O_C','ntc_at_H_peak_C','cut_s','energy_Wh']
                   for rval in [float(rows[z,n][k])]} for n in names} for z in ('seat','back')}
    files=['control/design.json','control/Bench.java','generated/cad/Lezhandr_R10_core.step','generated/P2/seams.json','generated/P2/pieces.json','poses.py']
    summary=dict(study='H01',reference_commit='7c9876ab5320dbbfa494f9a397beda354d315811',
        inputs_sha256={k:hashlib.sha256((BASE/k).read_bytes()).hexdigest() for k in files},
        human_heating_authorized=False,hardware_tested=False,certified=False,numerics=checks,
        transient_cases=len(rows),electrical_cases=len(events),contradictory_zero_commands=len(off),
        max_energy_residual_J_rounded=err,air_no_heater_cases=len(air),connector_cases=len(contacts),
        selected_results=results,scope='Boundary scenarios, not predictions of skin temperature or installed hardware. Counterexamples are expected.')
    save(out/'summary.json',summary)
    print(json.dumps({k:summary[k] for k in ['numerics','transient_cases','electrical_cases','contradictory_zero_commands']}))
    return summary

def build(out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        javac=['javac'] if shutil.which('javac') else ['java','-m','jdk.compiler/com.sun.tools.javac.Main']
        subprocess.run([*javac,'-source','17','-target','17','-Xlint:-options','-encoding','UTF-8','-d',tmp,
                        BASE/'control/Bench.java',HERE/'Transient.java',HERE/'electrical/Electrical.java'],check=True)
        for name,target in [('Electrical',out/'electrical'),('Transient',out)]:
            subprocess.run(['java','-cp',tmp,'r10.'+name,target],check=True)
    subprocess.run([sys.executable,'-B',HERE/'placement/run.py',out/'placement'],check=True)
    verify(out)
if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    if '--verify-only' in sys.argv[2:]:verify(folder)
    else:build(folder)
