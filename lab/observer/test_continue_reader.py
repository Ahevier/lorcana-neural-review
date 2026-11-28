"""Continuation routing and single-Air telemetry; synthetic artifacts only."""
import json
from pathlib import Path
import unittest
from observer import test_transfer_reader as legacy
from observer.transfer_reader import CONTINUE_RUN, concepts_index, transfer_detail, morning_report
from observer.moments import moment_detail, moments_index


class ContinueReaderTests(unittest.TestCase):
    write = legacy.TransferReaderTests.write
    publish = legacy.TransferReaderTests.publish
    def setUp(self):
        legacy.TransferReaderTests.setUp(self)
        self.folder = self.root / "planner/runs" / CONTINUE_RUN
        self.folder.mkdir(parents=True)
        self.mid = "ag26-" + "1" * 20
        self.index["examples"][0].update(id=self.mid,replay=f"observer/replays/{self.mid}.json")
        self.replay["id"]=self.mid
        self.replay["source"]["run"]=CONTINUE_RUN

    def test_continuation_replays_are_run_scoped(self):
        self.publish()
        index=moments_index(self.root,CONTINUE_RUN)
        self.assertEqual(index["requested_run"],CONTINUE_RUN)
        self.assertEqual(index["moments"][0]["source_run"],CONTINUE_RUN)
        replay=moment_detail(self.root,self.mid)
        self.assertEqual(replay["source_run"],CONTINUE_RUN)
        self.assertEqual(replay["frames"][0]["hand"][0]["name"],"Visible hand card")
        # A legacy mt26 id must not be accepted from this run's own index.
        self.index["examples"][0]["id"]="mt26-"+"2"*20
        self.write("observer/concepts.json",self.index)
        self.assertEqual(concepts_index(self.root,CONTINUE_RUN)["moments"],[])

    def test_continuation_descriptive_gate_is_not_a_withheld_test(self):
        self.write("protocol.json",{})
        self.write("air/status.json",{"stage":"training_gen_003","completed_generations":2,"evaluations":[
            {"name":"gate-g002-vs-AirG8","reporting_only":True,"games":4032,"score":.52,"lower":.5,"upper":.54},
            {"name":"final-best-vs-AirG8","reporting_only":True,"games":6000,"score":.53,"lower":.51,"upper":.55}]})
        data=transfer_detail(self.root,self.folder,{"available":False,"processes":[]})
        self.assertEqual([c["phase"] for c in data["lanes"][0]["checks"]],["training_gate","held_out"])
        self.assertFalse(data["lanes"][0]["checks"][0]["selection_used"])

    def test_continuation_only_has_one_air_lane_and_correct_report(self):
        self.write("protocol.json",{"deadline":"2026-11-27T02:02:00-05:00","training_deadline_epoch":1795759320})
        self.write("air/status.json",{"stage":"training_gen_001","completed_generations":0})
        self.write("air/progress.json",{"stage":"training_gen_001","games_completed":192,"games_planned":3840,"games_per_hour":3050})
        detail=transfer_detail(self.root,self.folder,{"available":False,"processes":[]})
        self.assertEqual([x["id"] for x in detail["lanes"]],["air"])
        self.assertEqual(detail["lanes"][0]["progress"]["current_games_completed"],192)
        self.assertEqual(detail["run_id"],CONTINUE_RUN)
        self.assertIn(CONTINUE_RUN,detail["concepts"]["index_url"])
        self.assertIsNotNone(detail["training_deadline"])
        path=self.folder/"MORNING_REPORT.md";path.write_text("# New continuation report")
        self.assertEqual(morning_report(self.root,CONTINUE_RUN),path.read_bytes())
