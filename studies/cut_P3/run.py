"""Produce and verify the P3 fabric pack from preserved CAD unfoldings."""
from collections import Counter
from pathlib import Path
import sys, tempfile, shutil, zipfile, hashlib
import fitz
import numpy as np
from shapely import Point, Polygon
from kit import (prep, font, actual, P2, H, HERE, ROOT, GEN, U, num, sizes,
                 read, write, req, save, load, mat)
from atlas import atlas
from rolls import export

def archive(path, files):
    with zipfile.ZipFile(path,'w') as z:
        for name,source in sorted(files.items()):
            zi=zipfile.ZipInfo(name,(2027,1,1,0,0,0))
            zi.external_attr=0o644<<16
            z.writestr(zi,source.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as z:
        req(z.testzip() is None,'archive')
        for name,source in files.items():req(z.read(name)==source.read_bytes(),'crc',name)

def build(out,tmp):
    font()
    ps,rolls=prep()
    out.mkdir(parents=True,exist_ok=True)
    docs=actual(out,ps)
    atlas(out,ps,rolls)
    byid={p['id']:p for p in ps}
    with fitz.open(out/'Lezhandr_P3_Atlas_RU.pdf') as book:
        req(len(book)==20 and len(book.get_toc())==20,'atlas')
        for i,page in enumerate(book):
            req(np.allclose([page.rect.width/U,page.rect.height/U],[420,297],atol=.01),'A3',i)
            req('ЛЕЖАНДР' in page.get_text() and 'P3' in page.get_text(),'caption',i)
        req(all(q['id'] in book[16].get_text() for q in read(P2/'sew_pairs.csv')),'seam chart')
        req(all(m['id']+'  REF' in book[17].get_text() for p in ps for m in p['ports']),'detail')
        book[-1].get_pixmap(matrix=fitz.Matrix(1.75,1.75),alpha=False).save(out/'Lezhandr_P3_Preview.png')
    nc=Counter()
    for p in ps:
        edge=Polygon(p['sew_outline_mm']).boundary
        for m in p['marks']:
            if m['layer']=='NOTCH':
                req(edge.distance(Point(m['uv_mm']))<1e-5,'off seam',p['id'],m)
                nc[m['label']]+=1
    req(len(nc)==481 and set(nc.values())=={2},'unpaired notches')
    fields='id num title sheet material quantity seam_allowance_mm role parent cut_outline_mm sew_outline_mm marks paths grain_mm ports xyz_border_mm'.split()
    save(tmp/'pieces.json',[{k:p[k] for k in fields if k in p} for p in ps])
    save(tmp/'markers.json',rolls)
    save(tmp/'pages.json',docs)
    save(tmp/'H02_references.json',[m for p in ps for m in p['ports']])
    write(tmp/'cut_list.csv',[dict(number=num(p),piece=p['id'],name=p['title'],material=mat[p['material']],
          quantity=1,length_mm=round(sizes(p)[0],4),width_mm=round(sizes(p)[1],4),
          allowance_mm=p['seam_allowance_mm'],first_page=int(p['sheet'].split('–')[0]),
          last_page=int(p['sheet'].split('–')[-1])) for p in ps])
    pairs=read(P2/'sew_pairs.csv')
    write(tmp/'sew_pairs.csv',[dict(**q,num_a=num(byid[q['a']]),num_b=num(byid[q['b']])) for q in pairs])
    shutil.copyfile(P2/'seams.json',tmp/'seams.json')
    def included(q):return not q['id'].startswith(('W03_','W04_','W05_','W06_'))
    hw=[q for q in read(P2/'hardware.csv') if included(q)]
    req(len(hw)==44 and set(s for q in hw for s in q['parts'].split())=={p['id'] for p in ps[55:]},'hardware')
    write(tmp/'hardware.csv',hw)
    save(tmp/'hardware.json',[m for m in load(P2/'hardware.json') if included(m)])
    shutil.copyfile(H/'H02_ports.svg',tmp/'H02_ports.svg')
    shutil.copyfile(HERE/'README.md',tmp/'README.md')
    (tmp/'dxf').mkdir()
    export(tmp/'dxf',[p for p in ps if p['material']!='webbing'],rolls)
    sources=[P2/s for s in ['pieces.json','seams.json','sew_pairs.csv','hardware.csv','hardware.json']]+[
             GEN/'panels.json',GEN/'inserts.csv',H/'results.json',H/'H02_ports.svg']
    stats=dict(release='P3',model='R10',references='H02',prototype_heating_enabled=False,
               production_ready=False,assisted_exit_only=True,atlas_A3=20,plotter_pages=len(docs),
               max_sheet_width_mm=round(max(d['width_mm'] for d in docs),3),
               max_sheet_length_mm=round(max(d['height_mm'] for d in docs),3),
               pieces=len(ps),covers=len(set(p['parent'] for p in ps[:55])),
               seam_pairs=len(pairs),segment_pairs=sum(len(q['segments']) for q in load(P2/'seams.json')),
               paired_notches=len(nc),verified_labels=sum(len(p['marks']) for p in ps),
               REF_only=sum(len(p['ports']) for p in ps),counts=dict(Counter(p['material'] for p in ps)),
               length_mm={**{k:r['length_mm'] for k,r in rolls.items()},'webbing':3395},
               inputs_sha256={s.relative_to(ROOT).as_posix():hashlib.sha256(s.read_bytes()).hexdigest() for s in sources})
    req(stats['counts']==dict(outer=49,technical=52,lining=14,webbing=18),'counts')
    save(tmp/'checks.json',stats)
    shutil.copyfile(tmp/'checks.json',out/'checks.json')
    archive(out/'Lezhandr_P3_DXF.zip',{p.relative_to(tmp).as_posix():p for p in tmp.rglob('*') if p.is_file()})
    print({k:v for k,v in stats.items() if k!='inputs_sha256'})

if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('python -B studies/cut_P3/run.py OUTPUT_DIRECTORY')
    with tempfile.TemporaryDirectory() as t:build(Path(sys.argv[1]),Path(t))
