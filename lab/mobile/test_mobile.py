"""Tests for the mobile adapter boundary, not a second rules implementation."""
import json
import random
import unittest
from unittest.mock import Mock
from server import App, Table, actor, Handler


class MobileChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=App()

    def table(self,seed=44):
        return Table(self.app.engine,self.app.images,['Amber','Amethyst'],seed=seed)

    def test_snapshot_keeps_opponent_hand_and_deck_order_private(self):
        t=self.table(); snap=t.snapshot()
        self.assertIsNone(snap['observation']['players'][1]['hand'])
        self.assertNotIn('deck',snap['observation']['players'][1])
        self.assertNotIn('seed',snap)
        self.assertNotIn('decks',snap)
        for player in snap['observation']['players']:
            self.assertNotIn('initial_physical',player)
        self.assertFalse(snap['actions'])

    def test_deck_import_rejects_unknown_and_invalid_decks(self):
        t=self.table()
        with self.assertRaises(ValueError): t.parse_deck('4 Definitely not a card')
        cid=t.decks[0][0]
        with self.assertRaises(ValueError): t.parse_deck('4 '+self.app.engine.cards[cid]['label'])

    def test_snapshot_labels_all_choices_and_advances_real_engine(self):
        t=self.table(); t.opening=False
        for _ in range(120):
            if t.state.winner is not None: break
            actions=t.engine.legal_actions(t.state)
            self.assertTrue(actions)
            seat=actor(t.state)
            if seat==0:
                snap=t.snapshot()
                self.assertEqual(len(snap['actions']),len(actions))
                self.assertTrue(all(a['label'] for a in snap['actions']))
            # Exercise choices without depending on the strength of a policy.
            a=t.rng.choice(actions)
            t.apply(a,seat)
            t.engine.assert_invariants(t.state)
        self.assertGreater(t.revision,20)
        json.dumps(t.snapshot())

    def test_checkpoint_restores_state_and_rng(self):
        t=self.table(); t.opening=False
        key=t.state.key(); rng=t.rng.getstate(); t.checkpoint()
        t.apply(t.engine.legal_actions(t.state)[0],actor(t.state))
        restored,random_state,length,steps=t.undo.pop()
        self.assertEqual(restored.key(),key)
        self.assertEqual(random_state,rng)
        self.assertEqual(length,0)
        self.assertEqual(steps,0)

    def test_unauthorized_cookie_rejected(self):
        h=object.__new__(Handler);h.server=Mock(app=self.app);h.headers={}
        self.assertFalse(h.authorized())
        h.headers={'Cookie':'table_access=wrong'}
        self.assertFalse(h.authorized())
        h.headers={'Cookie':'table_access='+self.app.key}
        self.assertTrue(h.authorized())

    def test_api_worker_authentication_and_origin_scope(self):
        h=object.__new__(Handler);h.server=Mock(app=self.app)
        h.server.allowed_origins={'https://private-ui.example'}
        h.headers={'Authorization':'Bearer wrong'};self.assertFalse(h.authorized())
        h.headers={'Authorization':'Bearer '+self.app.key};self.assertTrue(h.authorized())
        self.assertTrue(h.allowed_origin('https://private-ui.example'))
        for origin in ['https://private-ui.example.attacker.example','http://private-ui.example','https://unrelated.example',None]:
            self.assertFalse(h.allowed_origin(origin))

    def test_payment_description_matches_the_real_engine_charge(self):
        t=self.table();t.opening=False
        t.state=t.engine.scenario(hands=[['card:12'],[]],decks=[['card:12'],['card:52']],ink=(4,0))
        t.state.players[0].ink_drops=1
        snap=t.snapshot()
        index=next(i for i,a in enumerate(t.actions) if a['kind']=='play' and a.get('drops')==1)
        payment=snap['actions'][index]['payment'];before=(t.state.players[0].ready_ink,t.state.players[0].ink_drops)
        t.apply(t.actions[index],0)
        self.assertEqual(payment['ready_ink'],before[0]-t.state.players[0].ready_ink)
        self.assertEqual(payment['ink_drops'],before[1]-t.state.players[0].ink_drops)

    def test_hidden_under_cards_do_not_gain_identifying_cost_metadata(self):
        t=self.table();t.opening=False
        t.state=t.engine.scenario(boards=[[{'card':'card:2221','under':[{'card':'card:12','faceup':False}]}],[]])
        obs=t.engine.observation(t.state,0)
        self.assertIsNone(t.payment_view({'kind':'play_rule','method':'paid','zone':'under','index':0,'source_under':1},obs))


if __name__=='__main__': unittest.main()
