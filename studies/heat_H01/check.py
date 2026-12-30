"""Compare run outputs with the checked-in H01 numerical review."""
import sys,json,math,csv
from pathlib import Path
out=Path(sys.argv[1]);ref=Path(__file__).parent/'results'
def same(a,b,path):
    if type(a)!=type(b):raise ValueError(path)
    if isinstance(a,dict):
        if a.keys()!=b.keys():raise ValueError(path)
        for k,v in a.items():same(v,b[k],path+'/'+str(k))
    elif isinstance(a,list):
        if len(a)!=len(b):raise ValueError(path)
        for i,v in enumerate(a):same(v,b[i],path+'/'+str(i))
    elif isinstance(a,float):
        if not math.isclose(a,b,abs_tol=1e-5,rel_tol=1e-6): raise ValueError((path,a,b))
    elif a!=b:raise ValueError((path,a,b))
def read(file):
    if file.suffix=='.json':return json.loads(file.read_text())
    def num(x):
        try:return float(x)
        except ValueError:return x
    with file.open(newline='') as stream:
        return [[num(v) for v in row] for row in csv.reader(stream)]
for name,sub in [('summary.json','summary.json'),('transient.csv','transient.csv'),('connector.csv','connector.csv'),
    ('air_no_heater.csv','air_no_heater.csv'),('electrical.json','electrical/electrical.json'),
    ('seat_pressed4.csv','traces/seat_pressed4.csv'),('coverage.csv','placement/coverage.csv')]:
    same(read(ref/name),read(out/sub),name)
p=read(out/'placement/results.json')
q=read(ref/'placement.json')
for z in ('back','seat'):
    for name in ('service_over_active','active_cover_segments','overlap_cm3','pose_area_cm2'):
        same(p[z][name],q[z][name],z+'/'+name)
    for sv in ('SV003','SV004'):same(p[z]['seams'][sv]['gap_mm'],q[z]['seams'][sv]['gap_mm'],z+'/'+sv)
print('H01 reference tables reproduced. No equipment or human tests.')
