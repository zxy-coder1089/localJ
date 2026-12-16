"""Repair and check the 16 unpublished corpora in an isolated copy."""
import json
from datetime import datetime
from pathlib import Path
from local.common import REPO_ROOT, TESTCASES_DIR, KEY_TO_LABEL
from local.harness.answer_rules import SPECIAL, valid
from local.harness.identity import corpus_content_sha, code_sha, image_digest, judge_source_closure
from local.harness import runner
from local.tools.ref_check import check

def repair(q, cases):
    if q == 406:
        # The old sixth queue is impossible: the tallest person has k=4.
        cases[5] = dict(args=dict(people=[[1,4],[2,3],[3,2],[4,1],[5,0]]),
                        expected=[[5,0],[4,1],[3,2],[2,3],[1,4]])
    if q == 877:
        for c in cases:
            a = c["args"]["piles"]
            if sum(a) % 2 == 0:
                a[0] += 1 if a[0] < 500 else -1
            assert len(a)%2 == 0 and sum(a)%2 and min(a)>0 and max(a)<=500
    if q == 1450:
        for c in cases:
            a = c["args"]
            a["endTime"] = [max(s,e) for s,e in zip(a["startTime"],a["endTime"])]
            c["expected"] = sum(s<=a["queryTime"]<=e for s,e in zip(a["startTime"],a["endTime"]))
    if q == 1125:
        for c in cases:
            a = c["args"]
            rename = {"skill1":"skilla", "skill2":"skillb"}
            a["req_skills"] = [rename.get(s,s) for s in a["req_skills"]]
            a["people"] = [[rename.get(s,s) for s in skills] for skills in a["people"]]
            costs = {frozenset():0}
            for person in a["people"]:
                for team,n in list(costs.items()):
                    union = team.union(person)
                    costs[union] = min(costs.get(union,n+1),n+1)
            assert costs[frozenset(a["req_skills"])] == len(c["expected"])
    if q == 210 and not any(c["expected"] == [] for c in cases):
        cases.append(dict(args=dict(numCourses=2,prerequisites=[[1,0],[0,1]]),expected=[]))
    if q in SPECIAL:
        for c in cases:
            assert valid(q,c["expected"],c["args"],c["expected"]), (q,c)
    return cases

def main():
    plan = json.loads((REPO_ROOT/"archive_plan.json").read_text())
    assert image_digest() == plan["image"]
    runner.DOCKER_IMAGE = plan["image"]
    for s,state in plan["admission"].items():
        if state != "unverifiable":
            continue
        q = int(s)
        folder = TESTCASES_DIR/s
        meta = folder/"meta.json"
        if meta.exists():
            continue
        p = folder/"cases.json"
        before = corpus_content_sha(q)
        cases = json.loads(p.read_text())
        count = len(cases)
        repair(q,cases)
        p.write_text(json.dumps(cases, ensure_ascii=False,indent=1))
        refs = REPO_ROOT/"MCIBench-test/solutions/reference"/s
        good = {}
        for lang in ("python3","javascript","cpp","java","golang"):
            for path in sorted(refs.glob(f"{q}_{KEY_TO_LABEL[lang]}_ans*.txt"))[:2]:
                result = check(q,lang,path,max_cases=None,run_timeout_s=12)
                print(q,path.name,result["status"],result.get("correct"),flush=True)
                if (result["status"]=="Accepted" and result["total"]==len(cases)
                        and not result["dropped_unrepresentable"] and result["correct"]==len(cases)):
                    good[lang] = dict(file=path.name,sha=code_sha(path.read_text()))
                    break
            if len(good)>=2:
                break
        if len(good)<2:
            print("NOT VERIFIED",q,flush=True)
            continue
        record=dict(recorded_at=datetime.now().astimezone().isoformat(),operation="followup_crosscheck",
                    status="verified", reasons=[], n_cases_before=count,n_cases_after=len(cases),
                    n_cases_added=len(cases)-count, old_sha256=before,new_sha256=corpus_content_sha(q),
                    verification=dict(method="reference_solutions",languages=list(good), evidence=good,
                                      image=plan["image"],judge=dict(judge_source_closure())))
        meta.write_text(json.dumps(dict(n_cases=len(cases),publications=[record]),indent=1))

if __name__=="__main__":
    main()
