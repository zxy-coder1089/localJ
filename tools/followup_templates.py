"""Build corrected templates and a regeneration manifest in the follow-up workspace."""
import json
import re
from local.common import REPO_ROOT, SNIPPETS_DIR, load_snippet
from local.harness.render import extract_plain_entry
from local.tools.gen_arkts_templates import convert
from local.tools.submission_format import generation_prompt

MISSING = {26:"removeDuplicates(nums: Array<Int64>): Int64",
           1431:"kidsWithCandies(candies: Array<Int64>, extraCandies: Int64): Array<Bool>"}


def replacement(record, lang, snippet):
    prompt, sep, _ = record["prompt"].rpartition("Function/Class Interface:")
    if not sep:
        raise ValueError("missing prompt interface")
    prompt, count = re.subn(r"(?m)^- Programming Language: [^\n]+$",
                             f"- Programming Language: {lang}.", prompt)
    if count != 1:
        raise ValueError("missing language line")
    return dict(record, target_lang=lang, prompt=prompt + sep + "\n" + snippet + "\n", completion="")


def main():
    plan = json.loads((REPO_ROOT/"archive_plan.json").read_text())
    records = REPO_ROOT/"SFT/data/eval_materials/generation_eval1260.jsonl"
    data = {(r["problem_id"],r["target_lang"]):r for r in map(json.loads,records.read_text().splitlines())}
    changed = {}
    for q in plan["batches"]["eval10_all_v2"]["qids"]:
        if q in MISSING:
            cj = "class Solution {\n    func " + MISSING[q] + " {\n\n    }\n}"
            changed[q,"Cangjie"] = cj
        else:
            cj = load_snippet(q,"cangjie")
            if load_snippet(q,"arkts") != cj or "func " not in cj:
                continue
        ark = convert(cj)
        assert extract_plain_entry("arkts",ark)["method_name"] == extract_plain_entry("cangjie",cj)["method_name"]
        changed[q,"ArkTS"] = ark
    if len(changed)!=27:
        raise ValueError("Expected 23 mistaken and 4 absent prompts in a fresh copy")
    manifest = []
    for (q,lang),snippet in changed.items():
        key = (q,lang)
        record = replacement(data.get(key,data[q,"C++"]),lang,snippet)
        data[key] = record
        manifest.append(dict(record,prompt=generation_prompt(record["prompt"])))
    assert len(data)==12600
    for (q,lang),snippet in changed.items():
        (SNIPPETS_DIR/str(q)/f"{lang}.json").write_text(json.dumps(snippet))
    for dest,items in [(records,data.values()),(REPO_ROOT/"regenerate.jsonl",manifest)]:
        dest.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in items))
    print(len(data),"records",len(manifest),"prompts requiring fresh responses per model")


if __name__=="__main__":
    main()
