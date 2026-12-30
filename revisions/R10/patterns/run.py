#!/usr/bin/env python3
"""Build a fresh cold-fit pattern set. Usage: python run.py panels.json outdir"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from assembly import SewingBook
from output import export, nest, PDF_NAME


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False,
                               default=lambda v: v.tolist())+'\n', encoding='utf-8')


def table(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def check(book):
    ids = set()
    for job in book.hardware:
        if job['id'] in ids:
            raise ValueError('Duplicate hardware ' + job['id'])
        ids.add(job['id'])
        for piece in job['parts']:
            if piece not in book.parts:
                raise ValueError(piece)
    assigned = Counter()
    for seam in book.seams:
        for pair in seam['segments']:
            for name, i in pair.values():
                assigned[name, i] += 1
                if book.parts[name]['edges'][i] != seam['id']:
                    raise ValueError('Duplicate seam assignment')
    open_edges = []
    tiny = []
    for name, p in book.parts.items():
        sew, cut, a = p['sew_outline_mm'], p['cut_outline_mm'], p['seam_allowance_mm']
        if p['role'] == 'shell':
            for i, code in enumerate(p['edges']):
                if code in ('unpaired', 'ambiguous', 'unmapped'):
                    open_edges.append([name, i, code])
                elif assigned[name, i] != 1:
                    raise ValueError(f'Unclassified edge {name} {i}')
            if min(np.ptp(sew,axis=0)) < 20-1e-6:
                tiny.append(name)
        else:
            if not p['marks']:
                raise ValueError('Missing marking: ' + name)
            if p['role'] == 'curved_zipper_facing':
                continue
            if not np.allclose(np.ptp(sew, axis=0)+2*a, np.ptp(cut, axis=0), rtol=0, atol=1e-6):
                raise ValueError('Allowance mismatch: ' + name)
            if any(q['layer']=='FOLD' for q in p['paths']):
                if abs((np.ptp(cut[:,1])-2*a)/2-p['finished_width_mm']) > 1e-6:
                    raise ValueError('Incorrect fold: ' + name)
    if open_edges:
        book.warnings.append(f'{len(open_edges)} unmatched boundary segments')
    if tiny:
        book.warnings.append('Narrow parts to review: '+', '.join(tiny))
    return open_edges, tiny


def build(data):
    if isinstance(data, list):
        data = dict(panels=data)
    book = SewingBook(data.get('joins', []))
    for rec in data['panels']:
        book.add(rec)
    book.sew()
    for job in data.get('joins', []):
        book.join(job)
    for r in data.get('routes', []):
        book.route(r)
    return book


def connectivity(book):
    """Component incidence only. No statement about restraint or stability."""
    index = {p.get('source', p['id']):p['parent'] for p in book.parts.values()
             if p['role']=='shell'}
    graph = {k:set() for k in index.values()}
    for job in book.hardware:
        if 'a' not in job or 'b' not in job:
            continue
        a,b = index[job['a'][0]], index[job['b'][0]]
        graph[a].add(b)
        graph[b].add(a)
    components = []
    unseen = set(graph)
    while unseen:
        found, todo = set(), [min(unseen)]
        while todo:
            node = todo.pop()
            if node not in found:
                found.add(node)
                todo.extend(graph[node]-found)
        unseen -= found
        components.append(sorted(found))
    return components


def run(src, out):
    book = build(json.loads(src.read_text(encoding='utf-8')))
    unpaired, tiny = check(book)
    parts = list(book.parts.values())
    out.mkdir(parents=True, exist_ok=True)
    (out/'markers').mkdir(exist_ok=True)
    expected = {p['id'] for p in parts}
    stale = {p.stem for p in (out/'dxf').glob('*.dxf')} - expected
    if stale:
        raise ValueError('Use an empty output folder to avoid stale patterns')
    rolls = nest(book.parts, out/'markers')
    pages = export(book, out)
    for name, rows in [('pieces', parts), ('seams', book.seams), ('hardware', book.hardware),
                       ('markers', rolls), ('pages', pages)]:
        save(out / (name+'.json'), rows)
    cuts = []
    for p in parts:
        dims = np.ptp(p['cut_outline_mm'], axis=0)
        cuts.append(dict(id=p['id'], parent=p['parent'], material=p['material'], role=p['role'],
                         quantity=p['quantity'], allowance_mm=p['seam_allowance_mm'],
                         cut_length_mm=round(dims[0],3), cut_width_mm=round(dims[1],3),
                         finished_width_mm=p.get('finished_width_mm',''),
                         pages=' '.join(str(q['page']) for q in pages if q['panel']==p['id'])))
    table(out/'cut_list.csv', cuts)
    if book.seams:
        table(out/'sew_pairs.csv', [dict(id=s['id'], a=s['panels'][0], b=s['panels'][1],
              a_mm=round(s['lengths_mm'][0],4), b_mm=round(s['lengths_mm'][1],4),
              operation=s['operation'], zipper=s.get('zipper',''), start_mm=s.get('start_mm',''),
              stop_mm=s.get('stop_mm','')) for s in book.seams])
    if book.hardware:
        table(out/'hardware.csv', [dict(id=j['id'], type=j['type'], length_mm=round(j.get('length_mm',0),3),
              width_mm=j.get('width_mm',''), chain=j.get('chain',''), parts=' '.join(j['parts']))
              for j in book.hardware])
    strengths = [p['metric'] for p in parts if 'metric' in p]
    components = connectivity(book)
    if len(components)>1:
        book.warnings.append('Disconnected cover groups. Check the external join list.')
    summary = dict(release='P2 cold mock-up only', production_approved=False, fit_tested=False,
                   source_sha256=sha256(src.read_bytes()).hexdigest(),
                   patterns=len(parts), copies=sum(p['quantity'] for p in parts),
                   shells=len({p['parent'] for p in parts if p['role']=='shell'}),
                   shell_pieces=sum(p['role']=='shell' for p in parts),
                   seams=len(book.seams), seam_segments=sum(len(s['segments']) for s in book.seams),
                   max_seam_mismatch_mm=max((s['mismatch_mm'] for s in book.seams),default=0),
                   max_principal_pct=max((s['principal_pct'] for s in strengths),default=0),
                   max_reverse_pct=max((s['reverse_pct'] for s in strengths),default=0),
                   triangles=sum(s['triangles'] for s in strengths),
                   hardware=Counter(j['type'] for j in book.hardware),
                   joint_groups=components,
                   external_joins=sum('max_station_gap_mm' in j for j in book.hardware),
                   max_station_gap_mm=max((j.get('max_station_gap_mm',0.) for j in book.hardware), default=0.),
                   free_pull_before_fixation_mm={j['id']:j['nominal_free_mm'] for j in book.hardware
                                                if 'nominal_free_mm' in j},
                   marks=Counter(m['layer'] for p in parts for m in p['marks']),
                   roll_m={k:r['length_mm']/1000 for k,r in rolls.items()},
                   dxf_readback=len(parts), pdf=PDF_NAME, pdf_pages_checked=len(pages),
                   unmatched_edges=unpaired, narrow_shells=tiny, issues=book.warnings)
    save(out/'results.json',summary)
    return summary


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('out', type=Path)
    args=parser.parse_args()
    stats=run(args.input,args.out)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
