"""Search samples legal typed deck exceptions without decklist inputs."""
from collections import Counter
from copy import deepcopy
import random
import unittest

from engine import Engine,UnsupportedCard
from rules_catalog import effect
from search import random_deck,mutate,implementation_hashes


class SearchRuleChecks(unittest.TestCase):
    def setUp(self):
        definitions={}
        for n in range(20):
            key='card'+str(n)
            definitions[key]={'id':key,'label':key,'type':'Character','cost':2,'strength':2,'willpower':5,'lore':1,
                'base_name':key,'names':[key],'keywords':{},'effects':[],'statics':[],'song':False,
                'classifications':['Hunny'] if n>=15 else [],
                'colors':['Amber'] if n<15 else ['Ruby' if n%2 else 'Steel'],'inkable':True,'move_cost':0}
        definitions['card0'].update(colors=['Amber','Amethyst'],classifications=['Hunny'],statics=[{
            'static':'rule_modifier','rule':'deck_ink_exception','other':True,'filter':{'type':'Character','classification':'Hunny'}}])
        definitions['forbidden']=deepcopy(definitions['card1'])
        definitions['forbidden'].update(id='forbidden',base_name='forbidden',names=['forbidden'],colors=['Ruby'])
        self.e=Engine({'definitions':definitions,'catalog_sha256':'search-fixture'})

    def test_random_sampling_can_discover_off_color_cards_when_permission_is_present(self):
        decks=[random_deck(self.e.cards,['Amber','Amethyst'],random.Random(seed)) for seed in range(12)]
        self.assertTrue(any(any(self.e.cards[cid]['colors'] in [['Ruby'],['Steel']] for cid in deck) for deck in decks))
        for deck in decks:
            self.assertEqual(self.e.validate_deck(deck),[])
            self.assertEqual(len(deck),60)
            self.assertLessEqual(max(Counter(deck).values()),4)
            self.assertIn('card0',deck)
            self.assertNotIn('forbidden',deck)

    def test_permission_source_cannot_bootstrap_own_off_color_inclusion(self):
        # Amber/Ruby has no legal copy of the Amber/Amethyst provider. Steel
        # Hunny cards cannot become eligible merely because that provider exists
        # somewhere in the catalog.
        for seed in range(12):
            deck=random_deck(self.e.cards,['Amber','Ruby'],random.Random(seed))
            self.assertNotIn('card0',deck)
            self.assertFalse(any(self.e.cards[cid]['colors']==['Steel'] for cid in deck))
            self.assertEqual(self.e.validate_deck(deck),[])

    def test_mutation_maintains_base_colors_permission_and_copy_limits(self):
        rng=random.Random(45)
        deck=random_deck(self.e.cards,['Amber','Amethyst'],rng)
        self.assertTrue(any(self.e.cards[cid]['colors']==['Steel'] for cid in deck))
        for _ in range(18):
            deck=mutate(deck,self.e.cards,rng,changes=6)
            self.assertEqual(self.e.validate_deck(deck),[])
            self.assertEqual(len(deck),60)
            self.assertLessEqual(max(Counter(deck).values()),4)
            self.assertNotIn('forbidden',deck)
            if any(set(self.e.cards[cid]['colors'])-{'Amber','Amethyst'} for cid in deck):
                self.assertIn('card0',deck)

    def test_sampling_remains_deterministic_for_a_fixed_seed(self):
        first=random_deck(self.e.cards,['Amber','Amethyst'],random.Random(91))
        second=random_deck(self.e.cards,['Amber','Amethyst'],random.Random(91))
        self.assertEqual(first,second)
        self.assertEqual(mutate(first,self.e.cards,random.Random(33)),mutate(second,self.e.cards,random.Random(33)))

    def test_hashes_include_chosen_subscription_implementation(self):
        self.assertIn('chosen_rules.py',implementation_hashes())

    def test_nested_floating_trigger_is_validated_before_gameplay(self):
        child=effect('event',[{'op':'invent_unimplemented_operation'}])
        child['listen']={'events':['turn_end'],'side':'own'}
        self.e.cards['card1']['effects']=[effect('action',[{'op':'spawn_trigger','effect':child}])]
        with self.assertRaisesRegex(UnsupportedCard,'Unknown operation'):
            Engine(self.e.catalog)

    def test_nested_floating_trigger_subscription_is_validated(self):
        child=effect('event',[{'op':'draw','amount':1}])
        child['listen']={'events':['invent_unimplemented_event'],'side':'own'}
        self.e.cards['card1']['effects']=[effect('action',[{'op':'spawn_trigger','effect':child}])]
        with self.assertRaisesRegex(UnsupportedCard,'Unknown event subscription'):
            Engine(self.e.catalog)


if __name__=='__main__':
    unittest.main()
