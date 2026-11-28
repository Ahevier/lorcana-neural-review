"""Unit a52_one_challenger (known issue A52): Prince Charming - Protector of the Realm's PROTECTIVE PRESENCE
("Each turn, only one character can challenge.") after a Duo Shift onto the character that challenged.

Mickey Mouse & Minnie Mouse - Adventuring Duo is shifted onto Minnie Mouse - Spinning Skater and Mickey Mouse - True
Friend after True Friend challenged; Next Stop, Olympus readies the stack. The stack is the character that challenged
in either stacking order (8.10.8.3 "in any order", 8.10.5; B29's interim reading (a)): this engine finds True Friend's
'challenges' row through uid_aliases (`resolve_uid`). Before unit a52_one_challenger, Rust blocked the stack when True
Friend was the second base; engine-rs crates/engine/tests/fix_a52_one_challenger.rs is the Rust side. Built from the
review's probe.
"""
import unittest

import lab
from engine import Engine
from rules_catalog import load_catalog


class A52DuoChallenger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(load_catalog(lab.ROOT/'output/core/executable-graph.jsonld'))
        cls.ids={}
        for cid,c in cls.e.cards.items():
            cls.ids.setdefault(c['label'],cid)

    def settle(self,s,prefer=None):
        for _ in range(60):
            if not (s.pending or s.bag or s.selection):
                return s
            acts=self.e.legal_actions(s)
            pick=next((a for a in acts if prefer(a)),None) if prefer else None
            if pick is None:
                pick=next((a for a in acts if not a.get('skip') and a.get('accept') is not False),acts[0])
            s=self.e.step(s,pick)
        raise RuntimeError('did not settle')

    def test_the_duo_stack_is_the_challenger_in_either_stacking_order(self):
        C=self.ids.__getitem__
        duo,oly=C('Mickey Mouse & Minnie Mouse - Adventuring Duo'),C('Next Stop, Olympus')
        skater_c,friend_c=C('Minnie Mouse - Spinning Skater'),C('Mickey Mouse - True Friend')
        prince,thomas,filler=C('Prince Charming - Protector of the Realm'),C('Thomas - Wide-Eyed Recruit'),C("Hen Wen's Visions")
        board=lambda cards,ready=True: [{'card':c,'dry':True,'ready':ready} for c in cards]
        for order in ('friend_first','friend_second'):
            s=self.e.scenario(hands=[[duo,oly],[]],boards=[board([skater_c,friend_c]),board([prince])+board([thomas,thomas],ready=False)],
                              decks=[[filler]*6,[filler]*6],ink=(2,0))
            skater,friend=[b.uid for b in s.players[0].board]
            t1,t2=[b.uid for b in s.players[1].board if b.card==thomas]
            s=self.settle(self.e.step(s,{'kind':'challenge','source':friend,'target':t1}))
            self.assertFalse(any(a['kind']=='challenge' and a['source']==skater for a in self.e.legal_actions(s)))
            want=(friend,skater) if order=='friend_first' else (skater,friend)
            s=self.settle(self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='shift_variant' and tuple(a.get('sources',[]))==want)))
            stack=s.players[0].board[0]
            self.assertFalse(stack.ready,'onto a ready and an exerted character it enters exerted (8.10.4.2)')
            play=next(a for a in self.e.legal_actions(s) if a['kind']=='play' and s.players[0].hand[a['index']]==oly)
            s=self.settle(self.e.step(s,play),prefer=lambda a:a.get('target')==stack.uid)
            stack=s.players[0].board[0]
            self.assertTrue(stack.ready)
            self.assertIn({'kind':'challenge','source':stack.uid,'target':t2},self.e.legal_actions(s),order)


if __name__=='__main__':
    unittest.main()
