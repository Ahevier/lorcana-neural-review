"""Official 4.2 turn action, 7.5 private entry, and extra-ink fixtures."""
import unittest

import test_resolution
from rules_catalog import compile_effect


class InkRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        for c in self.e.cards.values():
            c['inkable']=True

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_4_2_normal_ink_reveals_card_and_consumes_one_turn_action(self):
        s=self.e.scenario(hands=[['hero','item'],[]])
        s=self.e.step(s,{'kind':'ink','index':0})
        self.assertTrue(s.players[0].inked)
        self.assertEqual(s.players[0].inked_count,1)
        self.assertEqual(s.players[0].ready_ink,1)
        self.assertFalse(any(a['kind']=='ink' for a in self.e.legal_actions(s)))
        self.assertEqual(s.public_events[-1],{'event':'reveal','player':0,'card':'hero'})
        inked=next(r for r in s.history if r['event']=='inked')
        self.assertEqual(inked['card'],'hero')
        entry=next(r for r in s.history if r['event']=='inkwell_entered')
        self.assertNotIn('card',entry)
        self.assertNotIn('card_instance',entry)

    def test_4_2_3_two_extra_ink_sources_allow_three_inks_not_reset_on_replay(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'During your turn, you may ink an additional card.'})]
        s=self.e.scenario(hands=[['item','song','other','shift'],[]],boards=[['hero','hero'],[]])
        for _ in range(3):
            s=self.e.step(s,{'kind':'ink','index':0})
        self.assertEqual(s.players[0].inked_count,3)
        self.assertFalse(any(a['kind']=='ink' for a in self.e.legal_actions(s)))
        self.e._remove(s,0,s.players[0].board[0],'hand')
        self.assertEqual(self.e.ink_limit(s,0),2)
        self.assertFalse(self.e.can_ink(s,0))

    def test_4_2_3_temporary_additional_permission_uses_shared_count_and_expires(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'This turn, you may ink an additional card.'})]
        s=self.e.scenario(hands=[['item','action','hero','other'],[]],decks=[['song']*3,['song']*3],ink=(2,0))
        s=self.e.step(s,{'kind':'ink','index':0})
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(self.e.ink_limit(s,0),2)
        s=self.e.step(s,{'kind':'ink','index':0})
        self.assertEqual(s.players[0].inked_count,2)
        self.assertFalse(self.e.can_ink(s,0))
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(self.e.ink_limit(s,0),1)
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(s.players[0].inked_count,0)
        self.assertFalse(s.players[0].inked)

    def test_4_2_discard_permission_still_requires_symbol_and_shared_turn_limit(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'You can ink cards from your discard.'})]
        self.e.cards['song']['inkable']=False
        s=self.e.scenario(boards=[['hero'],[]],decks=[['item','song'],[]],hands=[['other'],[]])
        s.players[0].discard.extend(s.players[0].deck);s.players[0].deck=[]
        self.assertIn({'kind':'ink','index':0,'zone':'discard'},self.e.legal_actions(s))
        self.assertNotIn({'kind':'ink','index':1,'zone':'discard'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'ink','index':0,'zone':'discard'})
        self.assertEqual(s.players[0].inkwell,['item'])
        self.assertEqual(s.players[0].discard,['song'])
        self.assertFalse(any(a['kind']=='ink' for a in self.e.legal_actions(s)))
        self.assertTrue(any(r['event']=='discard_left' and r['card']=='item' for r in s.history))

    def test_7_5_ramp_does_not_consume_normal_ink_or_reveal_private_card(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Put the top card of your deck into your inkwell facedown and exerted.'})]
        self.e.cards['song']['inkable']=False
        s=self.e.scenario(hands=[['action','hero'],[]],decks=[['song'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].inked_count,0)
        self.assertFalse(s.players[0].inked)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertIn({'kind':'ink','index':0},self.e.legal_actions(s))
        self.assertFalse(s.public_events)
        entries=[r for r in s.history if r['event']=='inkwell_entered']
        self.assertEqual(len(entries),1)
        self.assertNotIn('card',entries[0])
        self.assertNotIn('song',str(self.e.observation(s,1)))

    def test_7_5_each_physical_stack_card_triggers_entry_after_complete_action(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever a card is put into your inkwell, gain 1 lore.'})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Put chosen opposing character into their player's inkwell facedown and exerted."})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],[{'card':'other','under':[{'card':'item','faceup':False},{'card':'song','faceup':False}]},'hero']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(len(s.players[1].inkwell),3)
        self.assertEqual(s.players[1].ready_ink,0)
        self.assertEqual(s.players[1].lore,0)
        self.assertEqual(len(s.bag),3)
        self.assertEqual(len([r for r in s.history if r['event']=='inkwell_entered']),3)
        while s.bag:
            s=self.resolve(s)
        self.assertEqual(s.players[1].lore,3)

    def test_7_5_once_per_turn_ink_entry_resolves_once_for_multiple_cards(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Once during your turn, whenever a card is put into your inkwell, gain 1 lore.'})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Put chosen character of yours into their player's inkwell facedown and exerted."})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero',{'card':'other','under':[{'card':'item','faceup':False}]}],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':2})
        while s.bag:
            s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_7_5_opposing_exerted_entry_modifier_applies_to_ready_ramp(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':"While this character is exerted, cards enter opponents' inkwells exerted."})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Put the top card of your deck into your inkwell facedown.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],[{'card':'hero','ready':False}]],decks=[['item'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].inkwell[-1],'item')

    def test_4_2_3_replaying_extra_ink_source_does_not_reset_turn_count(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'During your turn, you may ink an additional card.'})]
        s=self.e.scenario(hands=[['item','song','other'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'ink','index':0})
        s=self.e.step(s,{'kind':'ink','index':0})
        self.e._remove(s,0,s.players[0].board[0],'hand')
        s=self.e.step(s,{'kind':'play','index':1,'exerted':False})
        self.assertEqual(s.players[0].inked_count,2)
        self.assertEqual(self.e.ink_limit(s,0),2)
        self.assertFalse(any(a['kind']=='ink' for a in self.e.legal_actions(s)))

    def test_power_surge_adds_two_physical_cards_each_without_revealing(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each player puts the top 2 cards of their deck into their inkwell facedown and exerted.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song'],['other']],ink=(2,1))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].inkwell[-2:],['hero','item'])
        self.assertEqual(s.players[1].inkwell[-1:],['other'])
        self.assertEqual([p.ready_ink for p in s.players],[0,1])
        self.assertEqual([p.inked_count for p in s.players],[0,0])
        self.assertEqual([r['player'] for r in s.history if r['event']=='inkwell_entered'],[0,0,1])
        self.assertFalse(s.public_events)
        self.assertNotIn('other',str(self.e.observation(s,0)))

    def test_exert_entire_inkwell_then_independent_character_instruction(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Exert all cards in your inkwell. Exert chosen opposing character with 2 ¤ or less.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['hero']],ink=(5,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].ready_ink,0)
        s=self.e.step(s,{'kind':'vm_target','target':1})
        self.assertFalse(s.players[1].board[0].ready)
        self.assertEqual(len(s.players[0].inkwell),5)

    def test_7_5_under_to_inkwell_emits_one_private_entry_for_each_card(self):
        self.e.cards['hero']['effects']=[{'trigger':'quests','operations':[{'op':'take_under','destination':'inkwell','exerted':True}],
                                         'optional':False,'cost':{},'alternative':None}]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':False},{'card':'song','faceup':False}]}],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.resolve(s)
        self.assertEqual(s.players[0].inkwell,['item','song'])
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].inked_count,0)
        entries=[r for r in s.history if r['event']=='inkwell_entered']
        self.assertEqual(len(entries),2)
        self.assertTrue(all('card' not in r and 'card_instance' not in r for r in entries))
        self.assertNotIn('song',str(self.e.observation(s,1)))


class CatalogInkPaymentChecks(unittest.TestCase):
    """Alex's ink rule (November 17): an ability whose cost, or whose first step, is an ink payment
    can't be used unless that payment can be made in full. Rules 1.5.3 ("A cost must be paid in
    full"), 4.4.3.4 (ink is paid by exerting ready ink cards, removing ink drops, or both, and costs
    "must be paid in full"), 6.1.5 (an [A] that pays ⬡ is a cost, not an effect), 6.1.4.1, and 8.4.1
    (Boost N ⬡: "Once during your turn, you may pay N ⬡ to …").

    Every Core card ability with an ink payment: activated abilities with ⬡ in the cost, Boost, and
    the costless "Once during your turn, you may pay N ⬡ to …" abilities. Each must not be offered
    while the player can't pay in full, with ready ink, ink drops or both, and must be offered once
    they can (nothing else in the test position stops any of them). The Rust twin is
    engine-rs/crates/engine/tests/ink_rule.rs."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        by={c['label']:cid for cid,c in cls.e.cards.items()}
        # Vanilla characters (two pairs that share a name, for Merlin's Wand), a vanilla location,
        # and Potato, an item with no ability that matters here.
        cls.x,cls.y,cls.z=(by[n] for n in ('Big Nose - Lovesick Poet','Darkwing Duck - Crime Fighter',"Don Karnage - Khan's Courier"))
        cls.place,cls.potato=by['Zootopia - Tundratown'],by['Potato']

    def abilities(self):
        out=[]
        for cid,c in self.e.cards.items():
            for i,effect in enumerate(c.get('effects') or []):
                if effect.get('trigger')!='activate':
                    continue
                cost=effect.get('cost') or {}
                first=(effect.get('operations') or [{}])[0]
                if cost.get('ink'):
                    out.append((c['label'],cid,i,cost['ink'],'cost'))
                elif self.e.costless_activation(effect) and first.get('op')=='pay':
                    out.append((c['label'],cid,i,first['amount'],'first step'))
            if 'Boost' in (c.get('keywords') or {}):
                out.append((c['label'],cid,None,c['keywords']['Boost'],'Boost'))
        return sorted(out,key=lambda a:(a[0],a[4]))

    def offered(self,cid,index,ready,drops):
        x,y,z=self.x,self.y,self.z
        s=self.e.scenario(hands=[[x,x,y,y,z],[]],boards=[[cid,x,y,self.place,self.potato],[x,y]],
                          decks=[[z]*10,[z]*10],ink=(ready,0))
        s.players[0].ink_drops=drops
        acts=self.e.legal_actions(s)
        if index is None:
            return any(a['kind']=='boost' and a['source']==1 for a in acts)
        return any(a['kind']=='activate' and a['source']==1 and a['effect']==index for a in acts)

    def test_every_ink_payment_ability_needs_the_full_payment(self):
        abilities=self.abilities()
        kinds=[kind for *_,kind in abilities]
        self.assertEqual((kinds.count('cost'),kinds.count('Boost'),kinds.count('first step')),(70,32,3),
                         "the Core catalog's abilities with an ink payment (a new card changes these counts)")
        wrong=[]
        for label,cid,index,n,kind in abilities:
            what=f'{label} ({kind}, {n} ⬡)'
            if self.offered(cid,index,n-1,0):
                wrong.append(f'{what}: offered with {n-1} ready ink')
            if self.offered(cid,index,0,n-1):
                wrong.append(f'{what}: offered with {n-1} ink drops')
            if not self.offered(cid,index,n,0):
                wrong.append(f'{what}: not offered with {n} ready ink')
            if not self.offered(cid,index,n-1,1):
                wrong.append(f'{what}: not offered with {n-1} ready ink and 1 drop')
            if not self.offered(cid,index,0,n):
                wrong.append(f'{what}: not offered with {n} ink drops')
        self.assertEqual(wrong,[])


if __name__=='__main__':
    unittest.main()
