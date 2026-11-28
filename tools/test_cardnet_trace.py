"""The learning-chain trace (tools/cardnet_trace.py) on fixture JSONs (tools/testdata/cardnet_trace/): a held-out
combination's row and a mechanism's row, the read sides that meet a combination's side, practice where present, the
markdown and the files.

  python3 -B -m unittest -v tools/test_cardnet_trace.py   (from engine-rs)
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cardnet_trace as ct  # noqa: E402

DATA = HERE / 'testdata' / 'cardnet_trace'
HELD = 'damage.every>damaged:opponent>banish.every.selector@next'


def load(name):
    return json.loads((DATA / name).read_text())


class Trace(unittest.TestCase):
    def setUp(self):
        self.rows = ct.trace([load('transfer.json')], load('counts.json'), load('practice.json'))

    def row(self, kind, key):
        found = [r for r in self.rows if r['row'] == kind and r['key'] == key]
        self.assertEqual(len(found), 1, f'{kind} {key}: {len(found)} rows')
        return found[0]

    def test_a_held_out_combination_follows_the_chain(self):
        r = self.row('combination', HELD)
        self.assertEqual(r['network'], 'T36')
        self.assertEqual(r['set'], 'validation')
        self.assertEqual(r['mechanism'], 'damaged:opponent>banish.every.selector')
        self.assertTrue(r['fact']['received'])
        self.assertEqual(r['fact']['test'], 'row_current_stats')
        self.assertEqual((r['relationship']['value_ab_mean'], r['relationship']['prior_x_ab_mean'], r['relationship']['pairs']), (0.2, 0.05, 4))
        ex = r['explored']
        # read sides opponent and any meet an opposing combination; own does not
        self.assertEqual(sorted(ex['keys']), ['damaged:any>banish.every.selector', 'damaged:opponent>banish.every.selector'])
        self.assertEqual((ex['opportunities'], ex['attempts'], ex['absent'], ex['absent_attempts']), (40, 9, 15, 3))
        self.assertAlmostEqual(ex['attempt_rate'], 9 / 40)
        self.assertAlmostEqual(ex['visit_share_mean'], (0.2 * 10 + 0.4 * 30) / 40)
        self.assertAlmostEqual(ex['absent_visit_share_mean'], (0.1 * 5 + 0.3 * 10) / 15)
        self.assertEqual(ex['cards_excluded_by_split'], ['Prince Phillip - Vanquisher of Foes'])
        self.assertIn('held out of practice', r['useful_target']['note'])
        d = r['decision']
        self.assertEqual((d['expected_direction_rate'], d['decision_rate'], d['blind_spots'], d['taught'], d['prior_x_mean']), (0.75, 0.5, 1, 4, 0.08))
        self.assertEqual(r['deck'], 'n/a until discovery')

    def test_a_self_side_meets_self_reads_only_and_practice_shows_where_present(self):
        r = self.row('combination', 'put_under.self>under:self>draw.count.amount@now')
        self.assertEqual(r['explored']['keys'], ['under:self>draw.count.amount'])
        self.assertEqual(r['explored']['opportunities'], 8)
        # a train combination: practice is looked up by its mechanism
        u = r['useful_target']
        self.assertEqual((u['key'], u['reliable_share'], u['verified'], u['verified_of'], u['flagged']), ('under:self>draw.count.amount', 0.6, 3, 4, False))

    def test_a_property_outside_the_checklist_and_the_counts_says_so(self):
        r = self.row('combination', 'apply.every>weird:own>apply.every.selector@now')
        self.assertIsNone(r['fact']['received'])
        self.assertIn('not in the checklist', r['fact']['note'])
        self.assertEqual(r['explored']['opportunities'], 0)
        self.assertIn('no counted read', r['explored']['note'])

    def test_mechanism_rows_pool_their_combinations(self):
        r = [x for x in self.rows if x['row'] == 'mechanism' and x['key'] == 'damaged:opponent>banish.every.selector']
        self.assertEqual(len(r), 1)
        r = r[0]
        self.assertEqual(r['network'], 'T36')
        self.assertEqual(r['explored']['opportunities'], 10)
        self.assertEqual(r['decision']['pairs'], 4)
        self.assertAlmostEqual(r['decision']['expected_direction_rate'], 0.75)
        # damaged:any meets the opposing combination too; damaged:own does not
        keys = {x['key'] for x in self.rows if x['row'] == 'mechanism' and x['network'] == 'T36'}
        self.assertIn('damaged:any>banish.every.selector', keys)
        own = [x for x in self.rows if x['row'] == 'mechanism' and x['key'] == 'damaged:own>banish.every.selector']
        self.assertEqual(len(own), 1)
        self.assertIsNone(own[0]['network'])
        self.assertIn('no transfer pairs', own[0]['decision']['note'])
        # a mechanism with no opportunity and no combination is left out unless asked for
        self.assertFalse(any(x['key'] == 'exerted:opponent>draw.exists.condition' for x in self.rows))
        every = ct.trace([load('transfer.json')], load('counts.json'), None, all_mechanisms=True)
        self.assertTrue(any(x['key'] == 'exerted:opponent>draw.exists.condition' for x in every))

    def test_networks_can_be_chosen(self):
        rows = lambda nets: [r for r in ct.trace([load('transfer.json')], load('counts.json'), None, networks=nets) if r['row'] == 'combination']
        self.assertEqual(len(rows(['T36'])), 3)
        self.assertEqual(rows(['another network']), [])

    def test_markdown_and_files(self):
        md = ct.markdown(self.rows)
        lines = md.strip().split('\n')
        self.assertEqual(len(lines), 2 + len(self.rows))
        self.assertTrue(lines[0].startswith('| row | network | key | fact | relationship | explored | useful target | decision | deck |'))
        held = [l for l in lines if HELD in l][0]
        self.assertIn('40 opportunities, attempted 22%', held)
        self.assertIn('1 reader cards excluded', held)
        self.assertIn('blind spots 1/4', held)
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as printed:
            prefix = str(Path(d) / 'trace')
            doc = ct.main(['--transfer', str(DATA / 'transfer.json'), '--counts', str(DATA / 'counts.json'),
                           '--practice', str(DATA / 'practice.json'), '--out', prefix])
            self.assertEqual(printed.getvalue(), ct.markdown(doc['rows']))
            self.assertEqual(doc['format'], 'lorcana-cardnet-trace/1')
            self.assertEqual(json.loads(Path(prefix + '.json').read_text())['rows'], doc['rows'])
            self.assertEqual(Path(prefix + '.md').read_text(), ct.markdown(doc['rows']))


if __name__ == '__main__':
    unittest.main()
