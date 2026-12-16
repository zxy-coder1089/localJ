import json
import tempfile
import unittest
from pathlib import Path

from local.harness.answer_rules import valid
from local.harness.output_protocol import OutputCollector, OutputVerifier, PREFIX
from local.harness.output_c import _emit
from local.harness.render import extract_plain_entry, render_c_arguments
from local.tools.run_batch import compute_trans_metrics


class FollowupTests(unittest.TestCase):
    def test_paired_translation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            good, bad = "Accepted", "Wrong Answer"
            sources = {}
            for q, (src,tgt) in enumerate([(good,good),(good,bad),(bad,good),
                                           (bad,bad),(None,good),(good,None)],1):
                sources[q,"c",1] = src
                if not tgt:
                    continue
                folder = root/str(q)
                folder.mkdir()
                (folder/f"{q}_c_cpp_1.json").write_text(json.dumps(dict(
                    state="SUCCESS",ac_status=tgt,total_testcases=1,total_correct=int(tgt==good))))
            metrics = compute_trans_metrics("m",list(range(1,7)),"c",["cpp"],1,root,sources,
                {(1,"c","cpp",1):(3,3),(4,"c","cpp",1):(0,1)})
            row = metrics["models"]["m"]["pairs"]["c->cpp"]
            self.assertEqual(row["translation_accuracy"],.6)
            self.assertEqual(row["correctness_preservation"],.5)
            self.assertEqual(row["error_repair_rate"],.5)
            self.assertEqual(row["paired_slots"],4)
            self.assertEqual(row["behavior_consistency"],.75)
            self.assertEqual(row["behavior_coverage"],.5)
            missing = compute_trans_metrics("m",[5],"c",["cpp"],1,root)["models"]["m"]["pairs"]["c->cpp"]
            for key in ("error_repair_rate","correctness_preservation","behavior_consistency"):
                self.assertIsNone(missing[key])

    def test_multiple_answers_and_collector(self):
        case = dict(args={"nums":[1,4,2,5,1]},expected=1)
        for value,want in [(3,"Accepted"),(2,"Wrong Answer"),(-1,"Wrong Answer")]:
            wire=PREFIX+json.dumps({"case":0,"op":0,"value":value})
            verifier=OutputVerifier(162,[case])
            self.assertEqual((verifier.feed(wire) or verifier.finish(0)).status,want)
            collector=OutputCollector(162,[case])
            collector.feed(wire)
            self.assertEqual(collector.finish(0).status,"Collected")
            self.assertEqual(collector.outputs,[value])
        self.assertFalse(valid(349,[1,1],{},[1,2]))
        self.assertTrue(valid(349,[2,1],{},[1,2]))
        self.assertFalse(valid(210,[1,0],dict(numCourses=2,prerequisites=[[1,0]]),[0,1]))
        self.assertFalse(valid(406,[[5,1],[5,0]],dict(people=[[5,0],[5,1]]),[]))
        self.assertTrue(valid(767,"babac",dict(s="aabbc"),"ababc"))
        self.assertFalse(valid(767,"",dict(s="abc"),"abc"))
        self.assertFalse(valid(791,"abc",dict(order="cba",s="abc"),"cba"))
        self.assertFalse(valid(905,[1,2],dict(nums=[1,2]),[2,1]))
        self.assertFalse(valid(1125,[0,0],dict(req_skills=["a","b"],people=[["a"],["b"]]),[0,1]))
        self.assertTrue(valid(2900,["b","c"],dict(words=["a","b","c"],groups=[0,0,1]),["a","c"]))

    def test_new_c_shapes(self):
        for typ in ("char***","double*","bool*","long long*","char"):
            self.assertIn("mci_end",_emit(0,0,typ,size="n",columns="sizes"))
        entry=extract_plain_entry("c","char * name(char * s) {}")
        decls,args=render_c_arguments(entry,{"s":"abc"})
        self.assertEqual(args,["s"])
        self.assertIn('abc',decls[0])
