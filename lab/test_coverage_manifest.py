"""Unsupported legal cards remain visible and tied to precise rules questions."""
import json
import gzip
import hashlib
import re
import unittest
from pathlib import Path
from rules_catalog import compile_catalog
from rules_audit import coverage_report


class CoverageManifestChecks(unittest.TestCase):
    def test_official_location_ruling_is_bound_to_catalog_and_source_snapshot(self):
        root=Path(__file__).resolve().parent
        catalog=compile_catalog()
        source=next(r for r in catalog['official_rulings'] if r['id']=='duo_combo_shift_locations')
        evidence=(root/source['local_evidence']).read_bytes()
        self.assertEqual(hashlib.sha256(evidence).hexdigest(),source['evidence_sha256'])
        record=json.loads(evidence)
        html=gzip.decompress((root/source['html_snapshot']).read_bytes())
        self.assertEqual(hashlib.sha256(html).hexdigest(),source['html_sha256'])
        self.assertIn(record['faq']['faq_html_fragment'],html.decode('utf-8'))
        self.assertEqual(source['updated_on'],'2026-09-02')
        self.assertEqual(set(source['applies_to']),{'card:3000','card:3070','card:3104'})

    def test_every_recorded_rule_anchor_matches_pinned_primary_text(self):
        root=Path(__file__).resolve().parent
        manifest=json.loads((root/'data/semantics-blockers.json').read_text())
        for row in manifest['records']:
            for anchor in row['rule_anchors']:
                text=(root/anchor['local_path']).read_text()
                match=re.search(r'(?<![\d.])'+re.escape(anchor['rule'])+r'\.(?=\s)',text)
                self.assertIsNotNone(match,(row['id'],anchor['rule']))
                self.assertEqual(anchor['text_line'],text[:match.start()].count('\n')+1)
                self.assertEqual(anchor['pdf_page'],text[:match.start()].count('\f')+1)

    def test_every_remaining_exclusion_has_an_explicit_unresolved_ruling(self):
        catalog=compile_catalog()
        root=Path(__file__).resolve().parent
        manifest=json.loads((root/'data/semantics-blockers.json').read_text())
        pending=[row for row in manifest['records'] if row['status']=='needs_ruling']
        self.assertEqual({row['id'] for row in pending},{row['id'] for row in catalog['excluded']})
        self.assertEqual(len(manifest['records']),8)
        for row in pending:
            self.assertTrue(row['question'])
            self.assertTrue(row['precise_ruling_needed'])
            self.assertTrue(row['official_sources'])
            self.assertTrue(row['rule_anchors'])
        for row in manifest['records']:
            if row['status'] in {'resolved_from_rules','resolved_official_ruling'}:
                self.assertIn(row['id'],catalog['definitions'])
                self.assertTrue(row['resolution']['derivation'])
                self.assertTrue(row['resolution']['tests'])
                self.assertFalse(row['resolution']['independent_rules_review'])
                if row['status']=='resolved_official_ruling':
                    self.assertTrue(row['resolution']['primary_source']['url'].startswith('https://www.takaratomy.co.jp/'))
                    self.assertEqual(row['resolution']['primary_source']['ruling_updated'],'2026-09-02')
        report=coverage_report(catalog)
        self.assertEqual(report['full_core_coverage'],not pending)
        self.assertFalse(report['independent_rules_review'])
        self.assertEqual(report['rules_blockers']['unresolved_card_count'],len(pending))


if __name__=='__main__':
    unittest.main()
