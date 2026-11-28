"""Official printing identities govern copy limits and canonical search inputs."""
from collections import Counter
import gzip
import hashlib
import random
import unittest

import lab

from benchmark import inspect_references
from cost_patterns import printed_names
from engine import Engine
from official_identity import canonicalize_official_cards
from rules_catalog import compile_catalog
from search import random_deck,mutate


class OfficialIdentityChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=compile_catalog()
        cls.e=Engine(cls.catalog)
        cls.colors={'Amethyst','Sapphire'}
        cls.fillers=[cid for cid,card in sorted(cls.e.cards.items())
                     if set(card['colors'])<=cls.colors and cid not in {'card:163','card:2251'}][:15]

    def deck_with(self,cards):
        deck=list(cards)
        for cid in self.fillers:
            deck.extend([cid]*min(4,60-len(deck)))
            if len(deck)==60:
                return deck
        raise AssertionError('Insufficient fixture fillers.')

    def reference(self,cards):
        return {'decks':[{'id':'synthetic','archetype':'fixture','source':'synthetic fixture','cards':cards}]}

    def test_count_adjustment_is_only_the_two_proven_official_identity_groups(self):
        evidence=self.catalog['official_card_identity']
        self.assertEqual(evidence['eligible_printed_name_entries_before'],1229)
        self.assertEqual(evidence['eligible_deck_building_identities'],1227)
        self.assertEqual(evidence['collapsed_printed_name_entries'],2)
        groups=evidence['merged_identity_groups']
        self.assertEqual({frozenset(g['merged_eligible_ids']) for g in groups},
                         {frozenset({'card:2251','card:2417'}),frozenset({'card:163','card:2460'})})
        self.assertTrue(all(group['canonical_id'] in self.e.cards for group in groups))
        self.assertEqual(self.catalog['counts']['eligible_cards'],1227)
        self.assertEqual(self.catalog['counts']['executable_cards']+self.catalog['counts']['excluded_cards'],1227)
        official=gzip.decompress((lab.ROOT/evidence['source_path']).read_bytes())
        self.assertEqual(hashlib.sha256(official).hexdigest(),evidence['source_uncompressed_sha256'])
        for group in groups:
            for printing in group['printing_aliases']:
                self.assertIn(printing['official_identity_record'].encode(),official)
                self.assertEqual(printing['deck_building_id'],group['deck_building_id'])

    def test_three_canonical_plus_two_alias_copies_exceeds_copy_limit(self):
        deck=self.deck_with(['card:2251']*3+['card:2417']*2)
        self.assertIn('more than four copies of a full card name',self.e.validate_deck(deck))

    def test_two_canonical_plus_two_alias_copies_are_one_playable_identity(self):
        deck=self.deck_with(['card:2251']*2+['card:2417']*2)
        self.assertEqual(self.e.validate_deck(deck),[])
        s=self.e.new_game([deck,deck],123)
        cards=s.players[0].hand+s.players[0].deck
        self.assertEqual(sum(cid=='card:2251' for cid in cards),4)
        self.assertNotIn('card:2417',cards)
        self.assertEqual(len({cid.instance for cid in cards}),60)

    def test_scenarios_normalize_aliases_in_hand_deck_board_and_under(self):
        s=self.e.scenario(hands=[['card:2460'],[]],decks=[['card:2417'],[]],
            boards=[[{'card':'card:2417','under':[{'card':'card:2460','faceup':True}]}],[]])
        self.assertEqual(s.players[0].hand,['card:163'])
        self.assertEqual(s.players[0].deck,['card:2251'])
        self.assertEqual(s.players[0].board[0].card,'card:2251')
        self.assertEqual(s.players[0].board[0].under[0]['card'],'card:163')
        self.assertEqual(self.e.canonical_card_id(2460),'card:163')

    def test_printed_name_spellings_match_without_reading_shift_only_aliases(self):
        card=self.e.cards['card:163']
        self.assertEqual(printed_names(card),{'Let It Go','Let it Go'})
        self.assertTrue(self.e.card_matches('card:2460',{'names':['Let it Go']}))
        self.assertTrue(self.e.card_matches('card:163',{'names':['Let It Go']}))
        fixture={'base_name':'Incrediboy','type':'Character','names':['Incrediboy','Syndrome']}
        self.assertEqual(printed_names(fixture),{'Incrediboy'})

    def test_random_deck_and_mutation_emit_only_canonical_card_ids(self):
        ids=['card:163','card:2251']+self.fillers[:13]
        cards={cid:self.e.cards[cid] for cid in ids}
        deck=random_deck(cards,self.colors,random.Random(5))
        self.assertEqual(set(deck),set(ids))
        self.assertEqual(max(Counter(deck).values()),4)
        deck=[('card:2460' if cid=='card:163' else 'card:2417' if cid=='card:2251' else cid) for cid in deck]
        changed=mutate(deck,cards,random.Random(7),changes=3)
        self.assertNotIn('card:2460',changed)
        self.assertNotIn('card:2417',changed)
        self.assertEqual(self.e.validate_deck(changed),[])

    def test_reference_lookup_accepts_alias_labels_and_ids_then_combines_counts(self):
        cards={'Let It Go':2,'card:2460':2}
        cards.update(Counter(self.deck_with([])[:56]))
        report=inspect_references(self.catalog,self.reference(cards))[0]
        self.assertEqual(report['supported_copies'],60)
        self.assertEqual(report['unknown_names'],[])
        self.assertEqual(report['ineligible_or_unresolved_names'],[])
        self.assertEqual(report['count_errors'],[])
        cards['Let it Go']=1
        report=inspect_references(self.catalog,self.reference(cards))[0]
        self.assertIn('Let It Go',report['count_errors'])

    def test_case_similarity_never_substitutes_for_official_identity_evidence(self):
        cards=[{'id':'card:1','name':'Case Name','source_ids':[1]},
               {'id':'card:2','name':'Case name','source_ids':[2]}]
        source_cards={n:{'name':card['name'],'fullName':card['name'],'fullIdentifier':str(n)}
                      for n,card in enumerate(cards,1)}
        official=('culture_invariant_id:1,deck_building_id:"'+'1'*40+'";'
                  'culture_invariant_id:2,deck_building_id:"'+'2'*40+'"').encode()
        source={'source_url':'https://example.invalid/fixture','source_path':'fixture',
                'source_uncompressed_sha256':hashlib.sha256(official).hexdigest()}
        result,aliases,evidence=canonicalize_official_cards(cards,source_cards,official,source)
        self.assertEqual(len(result),2)
        self.assertEqual(evidence['collapsed_printed_name_entries'],0)
        self.assertNotEqual(aliases['labels']['Case Name'],aliases['labels']['Case name'])
        with self.assertRaisesRegex(ValueError,'checksum'):
            canonicalize_official_cards(cards,source_cards,official+b'changed',source)


if __name__=='__main__':
    unittest.main()
