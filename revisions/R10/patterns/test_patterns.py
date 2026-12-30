"""Regression checks on R10 input, including negative controls. No file writes."""
import sys
import unittest
from pathlib import Path

import numpy as np

from run import build, check, connectivity
from geometry import metrics

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interfaces
import shell


class Patterns(unittest.TestCase):
    def setUp(self):
        self.data = shell.specs(interfaces.routes())

    def test_closure(self):
        book = build(self.data)
        self.assertEqual(check(book), ([], []))
        self.assertEqual(book.warnings, [])
        self.assertEqual(len(connectivity(book)), 1)
        self.assertTrue(all(t['mismatch_mm'] < .01 for t in book.seams))
        self.assertEqual(sum(s['operation'] == 'service_zipper' for s in book.seams),
                         sum(p.get('service_zip', False) for p in self.data['panels']))
        for job in book.hardware:
            if 'a' in job and 'b' in job:
                self.assertLess(job['max_station_gap_mm'], .01, job['id'])
        for key in ['Z01', 'Z02', 'Z06']:
            self.assertAlmostEqual(np.ptp(book.parts[key+'_LAP']['cut_outline_mm'][:, 1]), 154.)
        for route in self.data['routes']:
            p = book.parts[route['id']+'_SLEEVE']
            self.assertAlmostEqual(np.ptp(p['cut_outline_mm'][:, 1]), 70.)

    def test_double_allowance_rejected(self):
        book = build(self.data)
        p = book.parts[self.data['routes'][0]['id']+'_SLEEVE']
        p['cut_outline_mm'][:,1] *= 94/70
        with self.assertRaisesRegex(ValueError, 'Allowance mismatch'):
            check(book)

    def test_reversed_join(self):
        j = next(j for j in self.data['joins'] if j['id']=='Z01')
        j['b'][2:] = j['b'][2:][::-1]
        book = build(self.data)
        self.assertTrue(any('Mating station gap' in w and 'Z01' in w for w in book.warnings))

    def test_incomplete_hood(self):
        self.data['panels'] = [p for p in self.data['panels'] if p['id']!='H10_REAR_A']
        book = build(self.data)
        open_edges, _ = check(book)
        self.assertTrue(any(k.startswith('H10_REAR') for k,i,code in open_edges))

    def test_short_pull(self):
        j = next(j for j in self.data['joins'] if j['id']=='Z05b')
        j['pull_mm'] = 1160
        self.assertTrue(any('Pull too short' in w for w in build(self.data).warnings))

    def test_principal_metric(self):
        # Thin cell, small change in three sampled directions yet large shear.
        uv = np.array([[[0., 0.], [90., .2]], [[100.,0.],[190.,.2]]])
        xyz = np.dstack((uv, np.zeros((2,2))))
        xyz[:,:,1] *= 2
        score = metrics(xyz, uv)
        self.assertLess(score['edge_pct'], 2)
        self.assertGreater(score['principal_pct'], 99)


if __name__ == '__main__':
    unittest.main()
