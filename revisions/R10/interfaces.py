"""Physical reference for test wiring, sleeve lengths and exposed surface estimate."""
from pathlib import Path
import numpy as np
import json,math,sys
import shell

def routes():
    # Desk plugs are disconnected at the outer left edge before the complete sled moves.
    # Service lengths are free leads. These waypoints are NOT a bend-radius qualification.
    c=771.86;z=401.45
    records=[
    ('W01_POWER_TO_DESK',[(800,-570,136),(941,-558,152),(1090,-545,222),(1190,-532,460),(1220,-445,507),(1260,-330,524),(1260,-195,536)],250,'left plug','notebook power'),
    ('W02_USB_DATA',[(800,-540,106),(942,-525,134),(1060,-512,277),(1105,-508,470),(1150,-405,515),(1175,-330,530),(1175,-195,516)],250,'left plug','notebook data'),
    ('W03_BACK_HEATER',[(720,-505,98),(724,-422,105),(690,-362,175),(680,-295,277),(c,-210,z)],120,'external','EH08_BACK_CASSETTE'),
    ('W04_SEAT_HEATER',[(790,-505,90),(894,-380,92),(1040,-310,98),(1100,-210,108)],120,'external','EH08_SEAT_CASSETTE'),
    ('W05_BACK_NTC',[(675,-505,150),(651,-420,173),(622,-310,302),(c-28.68,-210,z+40.96)],120,'external','EH08_BACK_CASSETTE'),
    ('W06_SEAT_NTC',[(765,-505,117),(900,-389,116),(1135,-355,114),(1230,-210,108)],120,'external','EH08_SEAT_CASSETTE'),
    ('W07_Z01_INTERLOCK',[(734,-505,75),(860,-393,73),(878,0,78),(900,291,78),(1010,389,85),(1035,394,125),
                          (1035,394,258),(1035,368,319),(1035,298,345)],180,'manual at outside of roll (1035,394,258) before removing right bolster','Z01')]
    result=[dict(id=k,points_mm=pts,source='J10_EXTERNAL',end=end,disconnect=kind,
                 length_mm=round(d,3),sleeve_length_mm=math.ceil(d/5)*5,sleeve_width_mm=23,
                 service_mm=slack,minimum_blank_mm=math.ceil((d+slack+80)/25)*25,
                 status='planning only, verify ports, lead lengths, bends and strain relief on mockup')
            for k,pts,slack,kind,end in records for d in [float(np.linalg.norm(np.diff(pts,axis=0),axis=1).sum())]]

    r=next(r for r in result if r['end']=='Z01')
    pts=r['points_mm']
    split=pts.index((1035,394,258))
    sub=[]
    for segment in [pts[:split+1],pts[split:]]:
        length=np.linalg.norm(np.diff(segment,axis=0),axis=1).sum()
        sub.append(dict(axis_mm=round(float(length),3),sleeve_mm=math.ceil(length/5)*5,
                        minimum_blank_mm=math.ceil((length+90+80)/25)*25))
    r.update(sections=sub,sleeve_length_mm=sum(s['sleeve_mm'] for s in sub),
             minimum_blank_mm=sum(s['minimum_blank_mm'] for s in sub))
    return result

def passive_bound():
    # Hypothetical conductor, all test inputs specified here. No reference to measured properties.
    data=[]
    for area in (1,10,50):
        for length in (.5,.8,1.2):
            k=400.;delta=10.
            data.append(dict(k_W_mK=k,area_mm2=area,length_m=length,temperature_drop_K=delta,
                             transfer_W=k*area*1.e-6*delta/length,
                             area_for_5W_mm2=5*length*1.e6/(k*delta)))
    return dict(enabled=False,cases=data,scope='Hypothetical steady one-dimensional path with no contact or side losses. Not included in heat balance.')

def heat_area():
    p=shell.plan();items={r.key:r for r in p}
    def band(name,i,j):
        return float(shell.lengths(p,name)[i:j].sum()*(items[name].end-items[name].start)*1e-6)
    def end(name):
        u,v=np.array(items[name].outline).T
        return float(abs(u@np.roll(v,1)-v@np.roll(u,1))*.5e-6)
    # One skin of each primary surface, excluded contact surfaces and seam strips.
    areas=dict(hood=band('H10_ARCH',0,38),rear=end('H10_REAR'),upper=band('S10_SHOULDER',0,34),
              flap=band('K10_BRIDGE',2,3)+band('K10_BROW',3,5),flap_sides=2*end('K10_L'),quilt=band('L10_QUILT',0,12),
              toe=end('L10_TOE'),bolster_sides=2*band('B10_R',0,15))
    return dict(upper_area_m2=sum(areas.values()),components_m2=areas,base_area_m2=2.02*.8,
                scope='Estimate of outer patches, including side cushions. Openings, gaps and overlaps unmeasured.')
def save(out):
    out.mkdir(parents=True,exist_ok=True)
    for name,data in [('routes',routes()),('passive_bound',passive_bound()),('heat_area',heat_area()),('panels',shell.specs(routes()))]:
        (out/(name+'.json')).write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')
if __name__=='__main__':
    save(Path(sys.argv[1]))
