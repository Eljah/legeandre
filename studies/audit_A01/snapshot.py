"""Re-hash the three project manifests and check explicit engineering inputs."""
from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parents[2]
def check(manifest,prefix):
    src=json.loads((ROOT/manifest).read_text())["files"]
    mismatched=[]
    names=set()
    for d in src:
        p=ROOT/prefix/d['path']
        assert ROOT in p.resolve().parents
        if p in names or not p.is_file() or p.stat().st_size!=d['bytes'] or hashlib.sha256(p.read_bytes()).hexdigest()!=d['sha256']:
            mismatched.append(d['path'])
        names.add(p)
    return dict(manifest=manifest,listed=len(src),mismatches=mismatched)
out={}
for key in ['R08','R09']:
    out[key]=check('revisions/'+key+'/MANIFEST_SHA256.json','revisions/'+key)
out['E01']=check('studies/exit_E01/checks/ACTIONS_RESULT.json','')
out['CAD_sha256']=hashlib.sha256((ROOT/'revisions/R08/cad/model_R08.json').read_bytes()).hexdigest()
out['references']={'CURRENT':json.loads((ROOT/'CURRENT.json').read_text()),'R09':json.loads((ROOT/'revisions/R09/tests/summary.json').read_text())}
print(json.dumps(out,ensure_ascii=False,indent=2))
if any(out[k]['mismatches'] for k in ['R08','R09','E01']):raise SystemExit(1)
