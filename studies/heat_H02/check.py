"""H02: independent spectral solution, model limits and reference comparison. No I/O to heaters."""
import csv
import json
import math
from pathlib import Path
import sys
import numpy as np
from scipy.fft import dctn,idctn

here=Path(__file__).resolve().parent
out=Path(sys.argv[1])
def require(ok,msg):
    if not ok:raise AssertionError(msg)
def read(path):
    with path.open(encoding='utf-8') as f:return list(csv.DictReader(f))
def load(path):
    return json.loads(path.read_text(encoding='utf-8'))
def near(a,b,path):
    if isinstance(a,dict):
        require(a.keys()==b.keys(),path)
        for k in a:near(a[k],b[k],path+'/'+str(k))
    elif isinstance(a,list):
        require(len(a)==len(b),path)
        for i,x in enumerate(a):near(x,b[i],path+'/'+str(i))
    else:
        try:ok=math.isclose(float(a),float(b),rel_tol=1e-7,abs_tol=1e-5)
        except (ValueError,TypeError):ok=a==b
        require(ok,(path,a,b))
def spectral(zone):
    # Constant independent heat input minus zero-input solution with the same fixture.
    # Orthogonal discrete cosine basis, Neumann boundaries and exact integration to 300 s.
    n,R=(64,56) if zone=='back' else (52,68)
    def modes(count):
        return 4*(np.sin(.5*np.pi*np.arange(count)/count)/.005)**2
    lap=modes(n)[None,:]+modes(80)[:,None]
    src=np.zeros_like(lap)
    src[4:-4,4:-4]=1
    src*=144/R/(src.sum()*.005**2)
    A=np.zeros(lap.shape+(2,2))
    A[:,:,0,0]=-(4+1/.45+.012*lap)/1500
    A[:,:,1,1]=-14/800
    A[:,:,1,0]=A[:,:,0,1]=4/math.sqrt(1500*800)
    lam,v=np.linalg.eigh(A)
    b=v[:,:,0,:]*dctn(src,norm='ortho')[:,:,None]/math.sqrt(1500)
    z=b*np.expm1(lam*300)/lam
    return float(idctn(np.sum(v[:,:,1,:]*z,axis=2),norm='ortho').max()/math.sqrt(800))
state=load(here.parents[1]/'CURRENT.json')
require(state['prototype_heating_enabled'] is False and state['integrated_hardware_validation'] is False
        and state['production_ready'] is False,'cold only')
power=load(out/'power/power.json')
require(power['rows']==len(read(out/'power/power.csv'))==27648 and power['nonzero_in_above_subset']==0,'electrical coverage')
require(len(read(out/'controller.csv'))==71,'guard coverage')
rows=read(out/'thermal.csv')
table={(r['zone'],r['case']):r for r in rows}
require(len(table)==len(rows)==116,'matrix')
for path in ['controller.csv','power/power.json','power/feedback.csv','power/connector.csv','thermal.csv','cad/results.json']:
    f=here/'results'/Path(path).name if path!='cad/results.json' else here/path
    reader=load if path.endswith('.json') else read
    near(reader(f),reader(out/path),path)
old=read(here.parent/'heat_H01/results/transient.csv')
checks={}
for z,r,area in [('back',56,.1008),('seat',68,.0792)]:
    def num(c,k):return float(table[z,c][k])
    g=load(out/'cad/results.json')['zones'][z]
    require(g['active_m2']==area and g['service_to_active_projected_mm']>50,'fit')
    ref=spectral(z)
    err=abs(ref-num('normal','lift_300_K'))
    require(err<.001,'spectral')
    require(abs(num('normal','Q_J')-300*144/r)<1e-5,'energy input')
    require(num('design_frozen','off_s')==90 and num('pilot_strip','off_s')==10,'timing')
    require(num('design_triple','off_s')>0 and num('design_triple_unprotected','off_s')==-1,'D0')
    require(num('design_pressed4','H_peak_C')<float(next(t for t in old if t['zone']==z and t['scenario']=='pressed4')['peak_H_C']),'H01')
    if z=='seat':require(num('design_loss40','H_peak_C')>50 and num('design_loss40','array_at_H_C')<32,'counterexample lost')
    mesh=max(abs(num(label,k)-num(refined,k)) for label,refined in
             [('normal','baseline_dx'),('stress','stress_dx'),('pressed4','pressed4_dx'),('design_strip','design_strip_dx')]
             for k in ['H_peak_C','cover_peak_C'])
    require(mesh<.06,'coarse grid check')
    q=12*13.2**2/(.95*r*area)
    require(q*.01 < (35-28)/1.35,'local cap barrier')
    # Conservative envelope of the diagnostic pulse under the stated temperature and mass bounds.
    upper=28+10.1*max(q/750,10*5/400)
    require(upper<35,'pilot barrier')
    for (zone,c),row in table.items():
        if zone!=z:continue
        trace=read(out/'traces'/f'{z}_{c}.csv')
        require(len(trace)==721 and abs(num(c,'balance_J'))<1e-5,'trace '+c)
        for t in trace:
            require(all(math.isfinite(float(t[k])) for k in list(t)[:-1]),'nonfinite trace')
        if row['local_reduction']=='true':require(num(c,'H_peak_C')<35,c)
    checks[z]={'modal_lift_300_K':ref,'solver_diff_K':err,'grid_peak_diff_K':mesh,
               'worst_assumed_patch_W_m2':q,'diagnostic_upper_C':upper}
(out/'independent.json').write_text(json.dumps(checks,indent=2)+'\n')
print('Checked frozen signals, thermal counterexamples, STEP, guards and electrical faults',checks)
