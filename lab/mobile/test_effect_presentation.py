"""Cross-check prompt coverage against this engine and real suspended states."""
import ast
import json
from pathlib import Path
import subprocess
import unittest

from build import public_catalog
from effect_fixtures import prompt_table, legacy_snapshot, CASES
from presentation import action_view
from server import App


ROOT=Path(__file__).resolve().parent


def present(tables,catalog):
    script="const ep=require('./effects.js');let input='';process.stdin.on('data',s=>input+=s);process.stdin.on('end',()=>{const x=JSON.parse(input);process.stdout.write(JSON.stringify(x.tables.map(t=>ep.decorate(t,x.catalog))))});"
    result=subprocess.run(['node','-e',script],input=json.dumps({'tables':tables,'catalog':catalog}),
                          text=True,capture_output=True,cwd=ROOT,check=True)
    return json.loads(result.stdout)


class EffectPresentationChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=App();cls.catalog=public_catalog()

    def test_every_engine_vm_choice_kind_has_a_presenter(self):
        kinds=set()
        for path in ROOT.parent.glob('*.py'):
            if path.name.startswith('test'):
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                if not isinstance(node,ast.Dict):continue
                for key,value in zip(node.keys,node.values):
                    if isinstance(key,ast.Constant) and key.value=='kind' and isinstance(value,ast.Constant) and isinstance(value.value,str) and value.value.startswith('vm_'):
                        kinds.add(value.value)
        data=subprocess.check_output(['node','-e',"process.stdout.write(JSON.stringify(require('./effects.js').knownKinds))"],cwd=ROOT,text=True)
        self.assertEqual(kinds,set(json.loads(data)))

    def test_real_suspended_states_are_named_even_with_legacy_metadata(self):
        tables=[prompt_table(self.app,case) for case in CASES]
        snapshots=[legacy_snapshot(t) for t in tables]
        views=present(snapshots,self.catalog)
        for case,raw,view in zip(CASES,snapshots,views):
            with self.subTest(case=case):
                self.assertTrue(raw['actions'])
                self.assertNotEqual(view['effect']['title'],'Card effect')
                self.assertTrue(view['effect']['rules'])
                self.assertEqual([a['id'] for a in raw['actions']],[a['id'] for a in view['actions']])
                self.assertTrue(all(a.get('explained') for a in view['actions']))
                self.assertTrue(all('option ' not in a['label'] and 'undefined' not in a['label'] for a in view['actions']))
        zone=views[0]
        self.assertEqual(zone['effect']['title'],'Safety Rope')
        self.assertIn('Mickey Mouse',zone['actions'][0]['label'])
        self.assertIn('top of your deck',zone['actions'][0]['label'])
        # Commit that same original legal action, then inspect the real zone move.
        t=tables[0];cid=t.state.players[0].discard[0]
        t.apply(t.engine.legal_actions(t.state)[0],0)
        self.assertEqual(t.state.players[0].deck[0],cid)

    def test_metadata_keeps_choice_fields_needed_for_unambiguous_consequences(self):
        for fields in [{'pay':False},{'player':1},{'name':'A full card name'},
                       {'destination':'bottom'},{'reveal':False},{'move':True},
                       {'method':'free','decline_play':False,'bottom_cost_index':2}]:
            with self.subTest(fields=fields):
                view=action_view({'kind':'vm_playrule',**fields},0,'legacy',{})
                for key,value in fields.items():self.assertEqual(view[key],value)


if __name__=='__main__':
    unittest.main()
