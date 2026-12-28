"""Bind the special-interface batch (q23,1171,284,341,385,449,470,1237,535,1095).

Driver-level wrapping, same contract as search_api: the submission keeps its
LeetCode interface (ListNode / Iterator / NestedInteger / TreeNode /
MountainArray / CustomFunction / rand7); the wrapper converts raw arrays and
JSON strings into those objects, calls the subject, and emits plain protocol
values.  Expected values never enter the sandbox.  The judge-side (host)
acceptance rules for multi-answer or re-encoded problems live in
special_valid.valid and are wired into answer_rules by the stage builder.

The wrapped driver-level signature (virtual_sig) uses only typespec-native
types, so the standard renderers and OutputVerifier keep working unchanged.
"""
import json
import re

from local.harness.render import CParam
from local.harness.typespec import (
    Bool,
    DesignSig,
    Int,
    ListT,
    Param,
    PlainSig,
    Str,
)

SPECIAL = {23, 1171, 284, 341, 385, 449, 470, 1237, 535, 1095}
# Host-side acceptance rules beyond plain equality (see special_valid.py):
RULED = {1171, 470, 1237, 385, 449}


def custom(k, x, y):
    """The nine fixed increasing fixtures from special_cases.custom()."""
    return (x + y, x * y, x + 2 * y, 3 * x + y, x * x + y, x + y * y,
            x * x + y * y, x * y + x + y, 2 * x + 3 * y + 7)[k - 1]


def virtual_sig(qid):
    if qid == 23:
        return PlainSig('Solution', 'mciMergeK',
                        (Param('lists', ListT(ListT(Int()))),), ListT(Int()))
    if qid == 1171:
        return PlainSig('Solution', 'mciRemoveZero',
                        (Param('head', ListT(Int())),), ListT(Int()))
    if qid == 284:
        return DesignSig('PeekingIterator', (
            ('__init__', (Param('nums', ListT(Int())),), None),
            ('peek', (), Int()),
            ('next', (), Int()),
            ('hasNext', (), Bool()),
        ))
    if qid == 341:
        return PlainSig('Solution', 'mciFlatten', (Param('s', Str()),),
                        ListT(Int()))
    if qid == 385:
        return PlainSig('Solution', 'mciNestedJson', (Param('s', Str()),),
                        Str())
    if qid == 449:
        return PlainSig('Solution', 'mciCodec', (Param('s', Str()),), Str())
    if qid == 470:
        return PlainSig('Solution', 'mciRand10Seq',
                        (Param('n', Int()), Param('seed', Int())), ListT(Int()))
    if qid == 1237:
        return PlainSig('Solution', 'mciFindSolution',
                        (Param('function_id', Int()), Param('z', Int())),
                        ListT(ListT(Int())))
    if qid == 535:
        return PlainSig('Solution', 'mciTiny', (Param('url', Str()),), Str())
    if qid == 1095:
        return PlainSig('Solution', 'mciFindInMountain',
                        (Param('target', Int()), Param('mountainArr', ListT(Int()))),
                        Int())
    raise ValueError(qid)


def transform_cases(qid, cases):
    """Driver-side input projection. The verifier always sees the originals."""
    out = []
    for i, c in enumerate(cases):
        c = {k: v for k, v in c.items() if k in ('args', 'ops')}
        if qid == 341:
            c['args'] = {'s': json.dumps(c['args']['nestedList'],
                                         separators=(',', ':'))}
        elif qid == 449:
            c['args'] = {'s': json.dumps(c['args']['root'], separators=(',', ':'))}
        elif qid == 470:
            c['args'] = {**c['args'],
                         'seed': ((i + 1) * 2654435761) % (2 ** 31)}
        out.append(c)
    return out


# --------------------------------------------------------------------------
# Linked-list problems (q23, q1171)
# --------------------------------------------------------------------------

_LN_PY = '''class ListNode:
    def __init__(self, val=0, next=None):
        self.val = val
        self.next = next
'''

_LN_JS = '''function ListNode(val, next) {
    this.val = (val === undefined ? 0 : val);
    this.next = (next === undefined ? null : next);
}
'''

_LN_CPP = '''struct ListNode {
    int val;
    ListNode *next;
    ListNode(int x) : val(x), next(nullptr) {}
};
'''

_LN_JAVA = '''class ListNode {
    int val;
    ListNode next;
    ListNode() {}
    ListNode(int val) { this.val = val; }
    ListNode(int val, ListNode next) { this.val = val; this.next = next; }
}
'''

_LN_CS = '''public class ListNode {
    public int val;
    public ListNode next;
    public ListNode(int val = 0, ListNode next = null) {
        this.val = val;
        this.next = next;
    }
}
'''

_LN_GO = '''type ListNode struct {
    Val int
    Next *ListNode
}
'''

_LN_RUST = '''#[allow(dead_code)]
pub struct ListNode {
    pub val: i32,
    pub next: Option<Box<ListNode>>,
}
#[allow(dead_code)]
impl ListNode {
    pub fn new(val: i32) -> Self {
        ListNode { val, next: None }
    }
}
'''

_LN_CJ = '''class ListNode {
    public var val: Int64
    public var next: ?ListNode
    public init() {
        val = 0
        next = None
    }
    public init(v: Int64) {
        this.val = v
        next = None
    }
}
'''

_LN_TS = '''class ListNode {
    val: number;
    next: ListNode | null;
    constructor(val: number, next: ListNode | null) {
        this.val = val;
        this.next = next;
    }
}
'''

_LN_C = '''struct ListNode {
    int val;
    struct ListNode *next;
};
'''


def _linked(lang, qid):
    """(before, after, entry) for q23/q1171; the wrapper method name differs
    per language only where the renderer hard-codes conventions."""
    if lang == 'python3':
        before = _LN_PY
        if qid == 23:
            body = (
                'class Solution:\n'
                '    def mciMergeK(self, lists):\n'
                '        chains = []\n'
                '        for row in lists:\n'
                '            head = cur = None\n'
                '            for v in row:\n'
                '                node = ListNode(v)\n'
                '                if head is None:\n'
                '                    head = cur = node\n'
                '                else:\n'
                '                    cur.next = node\n'
                '                    cur = node\n'
                '            chains.append(head)\n'
                '        res = MciSubject().mergeKLists(chains)\n'
                '        out = []\n'
                '        while res is not None:\n'
                '            out.append(res.val)\n'
                '            res = res.next\n'
                '        return out\n')
            entry = {'method_name': 'mciMergeK'}
        else:
            body = (
                'class Solution:\n'
                '    def mciRemoveZero(self, head):\n'
                '        chain = cur = None\n'
                '        for v in head:\n'
                '            node = ListNode(v)\n'
                '            if chain is None:\n'
                '                chain = cur = node\n'
                '            else:\n'
                '                cur.next = node\n'
                '                cur = node\n'
                '        res = MciSubject().removeZeroSumSublists(chain)\n'
                '        out = []\n'
                '        while res is not None:\n'
                '            out.append(res.val)\n'
                '            res = res.next\n'
                '        return out\n')
            entry = {'method_name': 'mciRemoveZero'}
        return before, body, entry
    if lang == 'javascript':
        before = _LN_JS
        if qid == 23:
            body = (
                'function mciMergeK(lists) {\n'
                '    const chains = [];\n'
                '    for (const row of lists) {\n'
                '        let head = null, cur = null;\n'
                '        for (const v of row) {\n'
                '            const n = new ListNode(v);\n'
                '            if (head === null) { head = cur = n; } else { cur.next = n; cur = n; }\n'
                '        }\n'
                '        chains.push(head);\n'
                '    }\n'
                '    let res = mergeKLists(chains);\n'
                '    const out = [];\n'
                '    while (res !== null) { out.push(res.val); res = res.next; }\n'
                '    return out;\n'
                '}\n')
            entry = {'method_name': 'mciMergeK'}
        else:
            body = (
                'function mciRemoveZero(head) {\n'
                '    let chain = null, cur = null;\n'
                '    for (const v of head) {\n'
                '        const n = new ListNode(v);\n'
                '        if (chain === null) { chain = cur = n; } else { cur.next = n; cur = n; }\n'
                '    }\n'
                '    let res = removeZeroSumSublists(chain);\n'
                '    const out = [];\n'
                '    while (res !== null) { out.push(res.val); res = res.next; }\n'
                '    return out;\n'
                '}\n')
            entry = {'method_name': 'mciRemoveZero'}
        return before, body, entry
    if lang == 'cpp':
        before = _LN_CPP
        if qid == 23:
            body = (
                'class Solution {\n'
                'public:\n'
                '    vector<int> mciMergeK(vector<vector<int>> lists) {\n'
                '        vector<ListNode*> chains;\n'
                '        for (const auto& row : lists) {\n'
                '            ListNode* head = nullptr;\n'
                '            ListNode* cur = nullptr;\n'
                '            for (int v : row) {\n'
                '                ListNode* n = new ListNode(v);\n'
                '                if (!head) { head = cur = n; } else { cur->next = n; cur = n; }\n'
                '            }\n'
                '            chains.push_back(head);\n'
                '        }\n'
                '        ListNode* res = MciSubject().mergeKLists(chains);\n'
                '        vector<int> out;\n'
                '        while (res) { out.push_back(res->val); res = res->next; }\n'
                '        return out;\n'
                '    }\n'
                '};\n')
            entry = {'method_name': 'mciMergeK',
                     'param_types': ['vector<vector<int>>'],
                     'ret_type': 'vector<int>'}
        else:
            body = (
                'class Solution {\n'
                'public:\n'
                '    vector<int> mciRemoveZero(vector<int> head) {\n'
                '        ListNode* chain = nullptr;\n'
                '        ListNode* cur = nullptr;\n'
                '        for (int v : head) {\n'
                '            ListNode* n = new ListNode(v);\n'
                '            if (!chain) { chain = cur = n; } else { cur->next = n; cur = n; }\n'
                '        }\n'
                '        ListNode* res = MciSubject().removeZeroSumSublists(chain);\n'
                '        vector<int> out;\n'
                '        while (res) { out.push_back(res->val); res = res->next; }\n'
                '        return out;\n'
                '    }\n'
                '};\n')
            entry = {'method_name': 'mciRemoveZero',
                     'param_types': ['vector<int>'],
                     'ret_type': 'vector<int>'}
        return before, body, entry
    if lang == 'java':
        before = _LN_JAVA
        if qid == 23:
            body = (
                'class Solution {\n'
                '    public int[] mciMergeK(int[][] lists) {\n'
                '        java.util.List<ListNode> chains = new java.util.ArrayList<>();\n'
                '        for (int[] row : lists) {\n'
                '            ListNode head = null, cur = null;\n'
                '            for (int v : row) {\n'
                '                ListNode n = new ListNode(v);\n'
                '                if (head == null) { head = cur = n; } else { cur.next = n; cur = n; }\n'
                '            }\n'
                '            chains.add(head);\n'
                '        }\n'
                '        ListNode res = new MciSubject().mergeKLists(chains.toArray(new ListNode[0]));\n'
                '        java.util.List<Integer> out = new java.util.ArrayList<>();\n'
                '        while (res != null) { out.add(res.val); res = res.next; }\n'
                '        int[] arr = new int[out.size()];\n'
                '        for (int i = 0; i < arr.length; i++) arr[i] = out.get(i);\n'
                '        return arr;\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mciMergeK', 'param_types': ['int[][]'],
                     'ret_type': 'int[]'}
        else:
            body = (
                'class Solution {\n'
                '    public int[] mciRemoveZero(int[] head) {\n'
                '        ListNode chain = null, cur = null;\n'
                '        for (int v : head) {\n'
                '            ListNode n = new ListNode(v);\n'
                '            if (chain == null) { chain = cur = n; } else { cur.next = n; cur = n; }\n'
                '        }\n'
                '        ListNode res = new MciSubject().removeZeroSumSublists(chain);\n'
                '        java.util.List<Integer> out = new java.util.ArrayList<>();\n'
                '        while (res != null) { out.add(res.val); res = res.next; }\n'
                '        int[] arr = new int[out.size()];\n'
                '        for (int i = 0; i < arr.length; i++) arr[i] = out.get(i);\n'
                '        return arr;\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mciRemoveZero', 'param_types': ['int[]'],
                     'ret_type': 'int[]'}
        return before, body, entry
    if lang == 'csharp':
        before = _LN_CS
        if qid == 23:
            body = (
                'public class Solution {\n'
                '    public int[] MciMergeK(int[][] lists) {\n'
                '        var chains = new System.Collections.Generic.List<ListNode>();\n'
                '        foreach (var row in lists) {\n'
                '            ListNode head = null, cur = null;\n'
                '            foreach (var v in row) {\n'
                '                var n = new ListNode(v);\n'
                '                if (head == null) { head = cur = n; } else { cur.next = n; cur = n; }\n'
                '            }\n'
                '            chains.Add(head);\n'
                '        }\n'
                '        var res = new MciSubject().MergeKLists(chains.ToArray());\n'
                '        var mciOut = new System.Collections.Generic.List<int>();\n'
                '        while (res != null) { mciOut.Add(res.val); res = res.next; }\n'
                '        return mciOut.ToArray();\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'MciMergeK', 'param_types': ['int[][]'],
                     'ret_type': 'int[]'}
        else:
            body = (
                'public class Solution {\n'
                '    public int[] MciRemoveZero(int[] head) {\n'
                '        ListNode chain = null, cur = null;\n'
                '        foreach (var v in head) {\n'
                '            var n = new ListNode(v);\n'
                '            if (chain == null) { chain = cur = n; } else { cur.next = n; cur = n; }\n'
                '        }\n'
                '        var res = new MciSubject().RemoveZeroSumSublists(chain);\n'
                '        var mciOut = new System.Collections.Generic.List<int>();\n'
                '        while (res != null) { mciOut.Add(res.val); res = res.next; }\n'
                '        return mciOut.ToArray();\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'MciRemoveZero', 'param_types': ['int[]'],
                     'ret_type': 'int[]'}
        return before, body, entry
    if lang == 'golang':
        before = _LN_GO
        if qid == 23:
            body = (
                'func mciMergeK(lists [][]int) []int {\n'
                '    chains := make([]*ListNode, 0, len(lists))\n'
                '    for _, row := range lists {\n'
                '        var head, cur *ListNode\n'
                '        for _, v := range row {\n'
                '            n := &ListNode{Val: v}\n'
                '            if head == nil { head = n; cur = n } else { cur.Next = n; cur = n }\n'
                '        }\n'
                '        chains = append(chains, head)\n'
                '    }\n'
                '    res := mergeKLists(chains)\n'
                '    out := []int{}\n'
                '    for res != nil { out = append(out, res.Val); res = res.Next }\n'
                '    return out\n'
                '}\n')
            entry = {'method_name': 'mciMergeK', 'param_types': ['[][]int'],
                     'ret_type': '[]int'}
        else:
            body = (
                'func mciRemoveZero(head []int) []int {\n'
                '    var chain, cur *ListNode\n'
                '    for _, v := range head {\n'
                '        n := &ListNode{Val: v}\n'
                '        if chain == nil { chain = n; cur = n } else { cur.Next = n; cur = n }\n'
                '    }\n'
                '    res := removeZeroSumSublists(chain)\n'
                '    out := []int{}\n'
                '    for res != nil { out = append(out, res.Val); res = res.Next }\n'
                '    return out\n'
                '}\n')
            entry = {'method_name': 'mciRemoveZero', 'param_types': ['[]int'],
                     'ret_type': '[]int'}
        return before, body, entry
    if lang == 'rust':
        before = _LN_RUST
        chain_fn = (
            'fn mci_chain(row: &[i32]) -> Option<Box<ListNode>> {\n'
            '    match row.split_first() {\n'
            '        Some((v, rest)) => Some(Box::new(ListNode { val: *v, next: mci_chain(rest) })),\n'
            '        None => None,\n'
            '    }\n'
            '}\n')
        if qid == 23:
            body = (
                '#[allow(non_snake_case)]\n'
                'impl Solution {\n'
                '    pub fn mci_merge_k(lists: Vec<Vec<i32>>) -> Vec<i32> {\n'
                '        let chains: Vec<Option<Box<ListNode>>> = lists.iter().map(|r| mci_chain(r)).collect();\n'
                '        let mut res = Solution::merge_k_lists(chains);\n'
                '        let mut out = Vec::new();\n'
                '        while let Some(b) = res { out.push(b.val); res = b.next; }\n'
                '        out\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mci_merge_k',
                     'rust_params': [('lists', 'Vec<Vec<i32>>')],
                     'rust_ret': 'Vec<i32>'}
        else:
            body = (
                '#[allow(non_snake_case)]\n'
                'impl Solution {\n'
                '    pub fn mci_remove_zero(head: Vec<i32>) -> Vec<i32> {\n'
                '        let chain = mci_chain(&head);\n'
                '        let mut res = Solution::remove_zero_sum_sublists(chain);\n'
                '        let mut out = Vec::new();\n'
                '        while let Some(b) = res { out.push(b.val); res = b.next; }\n'
                '        out\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mci_remove_zero',
                     'rust_params': [('head', 'Vec<i32>')],
                     'rust_ret': 'Vec<i32>'}
        return before + chain_fn, body, entry
    if lang == 'cangjie':
        before = _LN_CJ
        walk = (
            'func mciWalk(p0: ?ListNode): ArrayList<Int64> {\n'
            '    let out = ArrayList<Int64>()\n'
            '    var p = p0\n'
            '    var go = true\n'
            '    while (go) {\n'
            '        match (p) {\n'
            '            case Some(node) =>\n'
            '                out.add(node.val)\n'
            '                p = node.next\n'
            '            case None =>\n'
            '                go = false\n'
            '        }\n'
            '    }\n'
            '    return out\n'
            '}\n')
        if qid == 23:
            body = (
                'class Solution {\n'
                '    func mciMergeK(lists: ArrayList<ArrayList<Int64>>): ArrayList<Int64> {\n'
                '        let chains = ArrayList<?ListNode>()\n'
                '        for (row in lists) {\n'
                '            var head: ?ListNode = None\n'
                '            var cur: ?ListNode = None\n'
                '            for (v in row) {\n'
                '                let n = ListNode(v)\n'
                '                if (head.isNone()) {\n'
                '                    head = n\n'
                '                    cur = n\n'
                '                } else {\n'
                '                    cur.getOrThrow().next = n\n'
                '                    cur = n\n'
                '                }\n'
                '            }\n'
                '            chains.add(head)\n'
                '        }\n'
                '        let carr = Array<?ListNode>(chains.size, repeat: None)\n'
                '        for (i in 0..chains.size) {\n'
                '            carr[i] = chains[i]\n'
                '        }\n'
                '        let res = MciSubject().mergeKLists(carr)\n'
                '        return mciWalk(res)\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mciMergeK',
                     'param_types': ['ArrayList<ArrayList<Int64>>'],
                     'ret_type': 'ArrayList<Int64>'}
        else:
            body = (
                'class Solution {\n'
                '    func mciRemoveZero(head: ArrayList<Int64>): ArrayList<Int64> {\n'
                '        var chain: ?ListNode = None\n'
                '        var cur: ?ListNode = None\n'
                '        for (v in head) {\n'
                '            let n = ListNode(v)\n'
                '            if (chain.isNone()) {\n'
                '                chain = n\n'
                '                cur = n\n'
                '            } else {\n'
                '                cur.getOrThrow().next = n\n'
                '                cur = n\n'
                '            }\n'
                '        }\n'
                '        let res = MciSubject().removeZeroSumSublists(chain)\n'
                '        return mciWalk(res)\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mciRemoveZero',
                     'param_types': ['ArrayList<Int64>'],
                     'ret_type': 'ArrayList<Int64>'}
        return before + walk, body, entry
    if lang == 'arkts':
        before = _LN_TS
        walk = (
            'function mciWalk(p0: ListNode | null): number[] {\n'
            '    const out: number[] = [];\n'
            '    let p = p0;\n'
            '    while (p !== null) { out.push(p.val); p = p.next; }\n'
            '    return out;\n'
            '}\n')
        if qid == 23:
            body = (
                'class Solution {\n'
                '    mciMergeK(lists: number[][]): number[] {\n'
                '        const chains: (ListNode | null)[] = [];\n'
                '        for (const row of lists) {\n'
                '            let head: ListNode | null = null;\n'
                '            let cur: ListNode | null = null;\n'
                '            for (const v of row) {\n'
                '                const n = new ListNode(v, null);\n'
                '                if (head === null) { head = n; cur = n; } else { cur!.next = n; cur = n; }\n'
                '            }\n'
                '            chains.push(head);\n'
                '        }\n'
                '        const res = new MciSubject().mergeKLists(chains);\n'
                '        return mciWalk(res);\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mciMergeK',
                     'param_types': ['number[][]'], 'ret_type': 'number[]'}
        else:
            body = (
                'class Solution {\n'
                '    mciRemoveZero(head: number[]): number[] {\n'
                '        let chain: ListNode | null = null;\n'
                '        let cur: ListNode | null = null;\n'
                '        for (const v of head) {\n'
                '            const n = new ListNode(v, null);\n'
                '            if (chain === null) { chain = n; cur = n; } else { cur!.next = n; cur = n; }\n'
                '        }\n'
                '        const res = new MciSubject().removeZeroSumSublists(chain);\n'
                '        return mciWalk(res);\n'
                '    }\n'
                '}\n')
            entry = {'method_name': 'mciRemoveZero',
                     'param_types': ['number[]'], 'ret_type': 'number[]'}
        return before + walk, body, entry
    if lang == 'c':
        before = _LN_C + (
            'static struct ListNode* mci_chain(const int* row, int n) {\n'
            '    struct ListNode* head = NULL;\n'
            '    struct ListNode* cur = NULL;\n'
            '    for (int i = 0; i < n; i++) {\n'
            '        struct ListNode* node = (struct ListNode*)malloc(sizeof(struct ListNode));\n'
            '        node->val = row[i];\n'
            '        node->next = NULL;\n'
            '        if (!head) { head = cur = node; } else { cur->next = node; cur = node; }\n'
            '    }\n'
            '    return head;\n'
            '}\n'
            'static int* mci_walk(struct ListNode* res, int* returnSize) {\n'
            '    int cap = 0;\n'
            '    for (struct ListNode* p = res; p; p = p->next) cap++;\n'
            '    int* out = (int*)malloc(sizeof(int) * (cap ? cap : 1));\n'
            '    int i = 0;\n'
            '    for (struct ListNode* p = res; p; p = p->next) out[i++] = p->val;\n'
            '    *returnSize = cap;\n'
            '    return out;\n'
            '}\n')
        if qid == 23:
            body = (
                'int* mci_merge_k(int** lists, int* listsColSize, int listsSize, int* returnSize) {\n'
                '    struct ListNode** chains = (struct ListNode**)malloc(sizeof(struct ListNode*) * (listsSize ? listsSize : 1));\n'
                '    for (int i = 0; i < listsSize; i++) chains[i] = mci_chain(lists[i], listsColSize[i]);\n'
                '    struct ListNode* res = mergeKLists(chains, listsSize);\n'
                '    return mci_walk(res, returnSize);\n'
                '}\n')
            entry = {'method_name': 'mci_merge_k',
                     'c_ret': 'int*',
                     'c_params': [CParam('int**', 'lists'),
                                  CParam('int*', 'listsColSize'),
                                  CParam('int', 'listsSize'),
                                  CParam('int*', 'returnSize')]}
        else:
            body = (
                'int* mci_remove_zero(int* head, int headSize, int* returnSize) {\n'
                '    struct ListNode* chain = mci_chain(head, headSize);\n'
                '    struct ListNode* res = removeZeroSumSublists(chain);\n'
                '    return mci_walk(res, returnSize);\n'
                '}\n')
            entry = {'method_name': 'mci_remove_zero',
                     'c_ret': 'int*',
                     'c_params': [CParam('int*', 'head'),
                                  CParam('int', 'headSize'),
                                  CParam('int*', 'returnSize')]}
        return before, body, entry
    raise ValueError(lang)


# --------------------------------------------------------------------------
# q284 PeekingIterator (design) and q341 NestedIterator (flattening)
# --------------------------------------------------------------------------

_ITER_BEFORE_PY = '''class Iterator:
    def __init__(self, nums):
        self._data = list(nums)
        self._i = 0

    def hasNext(self):
        return self._i < len(self._data)

    def next(self):
        v = self._data[self._i]
        self._i += 1
        return v
'''

_PEEK_AFTER_PY = '''class PeekingIterator:
    def __init__(self, nums):
        self._s = MciSubject(Iterator(nums))

    def peek(self):
        return self._s.peek()

    def next(self):
        return self._s.next()

    def hasNext(self):
        return self._s.hasNext()
'''

_ITER_BEFORE_JS = '''function MciBaseIter(nums) {
    this._d = nums.slice();
    this._i = 0;
}
MciBaseIter.prototype.hasNext = function () { return this._i < this._d.length; };
MciBaseIter.prototype.next = function () { return this._d[this._i++]; };
'''

_PEEK_AFTER_JS = '''var PeekingIterator = function (nums) {
    this._s = new MciSubject(new MciBaseIter(nums));
};
PeekingIterator.prototype.peek = function () { return this._s.peek(); };
PeekingIterator.prototype.next = function () { return this._s.next(); };
PeekingIterator.prototype.hasNext = function () { return this._s.hasNext(); };
'''

_ITER_BEFORE_CPP = '''class Iterator {
    std::vector<int> _d;
    size_t _i = 0;
public:
    Iterator(const std::vector<int>& nums) : _d(nums) {}
    Iterator(const Iterator& o) : _d(o._d), _i(o._i) {}
    int next() { return _d[_i++]; }
    bool hasNext() const { return _i < _d.size(); }
};
'''

_PEEK_AFTER_CPP = '''class PeekingIterator {
    MciSubject _s;
public:
    PeekingIterator(const std::vector<int>& nums) : _s(nums) {}
    int peek() { return _s.peek(); }
    int next() { return _s.next(); }
    bool hasNext() const { return _s.hasNext(); }
};
'''

_ITER_BEFORE_JAVA = '''class MciArrayIter implements java.util.Iterator<Integer> {
    private final int[] _d;
    private int _i = 0;
    MciArrayIter(int[] nums) { _d = nums; }
    public boolean hasNext() { return _i < _d.length; }
    public Integer next() { return _d[_i++]; }
}
'''

_PEEK_AFTER_JAVA = '''class PeekingIterator {
    private final MciSubject _s;
    PeekingIterator(int[] nums) { _s = new MciSubject(new MciArrayIter(nums)); }
    public Integer peek() { return _s.peek(); }
    public Integer next() { return _s.next(); }
    public boolean hasNext() { return _s.hasNext(); }
}
'''

_ITER_BEFORE_CS = '''internal class MciIntSeq : System.Collections.Generic.IEnumerable<int> {
    private readonly int[] _d;
    public MciIntSeq(int[] nums) { _d = nums; }
    public System.Collections.Generic.IEnumerator<int> GetEnumerator() {
        for (int i = 0; i < _d.Length; i++) yield return _d[i];
    }
    System.Collections.IEnumerator System.Collections.IEnumerable.GetEnumerator() {
        return GetEnumerator();
    }
}
'''

_PEEK_AFTER_CS = '''class PeekingIterator {
    private readonly MciSubject _s;
    public PeekingIterator(int[] nums) {
        var it = new MciIntSeq(nums).GetEnumerator();
        it.MoveNext();
        _s = new MciSubject(it);
    }
    public int Peek() { return _s.Peek(); }
    public int Next() { return _s.Next(); }
    public bool HasNext() { return _s.HasNext(); }
}
'''

_ITER_BEFORE_GO = '''type Iterator struct {
    d []int
    i int
}

func (it *Iterator) hasNext() bool { return it.i < len(it.d) }

func (it *Iterator) next() int {
    v := it.d[it.i]
    it.i++
    return v
}
'''

_PEEK_AFTER_GO = '''type PeekingIterator struct {
    s *mciSubject
}

func Constructor(nums []int) *PeekingIterator {
    return &PeekingIterator{s: mciSubjectNew(&Iterator{d: nums})}
}

func (this *PeekingIterator) Peek() int { return this.s.peek() }

func (this *PeekingIterator) Next() int { return this.s.next() }

func (this *PeekingIterator) HasNext() bool { return this.s.hasNext() }
'''

_PEEK_AFTER_RUST = '''#[allow(non_snake_case)]
struct PeekingIterator {
    s: MciSubject,
}

#[allow(non_snake_case)]
impl PeekingIterator {
    fn new(nums: Vec<i32>) -> Self {
        PeekingIterator { s: MciSubject::new(nums.into_iter()) }
    }
    fn peek(&mut self) -> i32 { self.s.peek() }
    fn next(&mut self) -> i32 { self.s.next() }
    fn hasNext(&mut self) -> bool { self.s.has_next() }
}
'''

_ITER_BEFORE_TS = '''class IntIterator {
    private d: number[];
    private i: number;
    constructor(nums: number[]) {
        this.d = nums.slice();
        this.i = 0;
    }
    next(): number {
        const v = this.d[this.i];
        this.i++;
        return v;
    }
    hasNext(): boolean { return this.i < this.d.length; }
}
'''

_PEEK_AFTER_TS = '''class PeekingIterator {
    private s: MciSubject;
    constructor(nums: number[]) {
        this.s = new MciSubject(new IntIterator(nums));
    }
    peek(): number { return this.s.peek(); }
    next(): number { return this.s.next(); }
    hasNext(): boolean { return this.s.hasNext(); }
}
'''

_ITER_BEFORE_CJ = '''class IntIterator {
    private var d: Array<Int64>
    private var i: Int64
    public init(nums: Array<Int64>) {
        d = nums
        i = 0
    }
    public func next(): Int64 {
        let v = d[i]
        i += 1
        return v
    }
    public func hasNext(): Bool {
        return i < d.size
    }
}
'''

_PEEK_AFTER_CJ = r'''class PeekingIterator {
    private var s: MciSubject
    public init(nums: Array<Int64>) {
        s = MciSubject(IntIterator(nums))
    }
    public func peek(): Int64 {
        return s.peek()
    }
    public func next(): Int64 {
        return s.next()
    }
    public func hasNext(): Bool {
        return s.hasNext()
    }
}
func mciTrace(idx: Int64, nums: Array<Int64>, ops: Array<Int64>): Unit {
    let obj = PeekingIterator(nums)
    let prefix = "MCIBENCH_OUTPUT_V1 {\"case\":" + idx.toString() + ",\"op\":"
    println(prefix + "0,\"value\":null}")
    for (j in 0..ops.size) {
        var value = ""
        if (ops[j] == 0) {
            value = obj.peek().toString()
        } else if (ops[j] == 1) {
            value = obj.next().toString()
        } else {
            value = obj.hasNext().toString()
        }
        println(prefix + (j+1).toString() + ",\"value\":" + value + "}")
    }
}
'''

_ITER_BEFORE_C = '''struct Iterator {
    bool (*hasNext)();
    int (*next)();
};

struct PeekingIterator;
struct PeekingIterator* Constructor(struct Iterator*);
int peek(struct PeekingIterator*);
int next(struct PeekingIterator*);
bool hasNext(struct PeekingIterator*);
static const int* mci_nums;
static int mci_n;
static int mci_pos;

static bool mci_it_has_next(void) { return mci_pos < mci_n; }

static int mci_it_next(void) {
    int v = mci_nums[mci_pos];
    mci_pos++;
    return v;
}

struct PeekingIterator* mci_peeking_create(const int* nums, int n) {
    mci_nums = nums;
    mci_n = n;
    mci_pos = 0;
    struct Iterator* it = (struct Iterator*)malloc(sizeof(struct Iterator));
    it->hasNext = mci_it_has_next;
    it->next = mci_it_next;
    return Constructor(it);
}

int mci_peek_fwd(struct PeekingIterator* obj) { return peek(obj); }

int mci_next_fwd(struct PeekingIterator* obj) { return next(obj); }

bool mci_hasnext_fwd(struct PeekingIterator* obj) { return hasNext(obj); }
'''

# q341: NestedInteger provider + flatten wrapper per language.

_NESTED_BEFORE_PY = '''class NestedInteger:
    def __init__(self, value=None):
        self._int = value
        self._list = None

    def isInteger(self):
        return self._int is not None

    def getInteger(self):
        return self._int

    def setInteger(self, value):
        self._int = value

    def add(self, elem):
        if self._list is None:
            self._list = []
        self._list.append(elem)

    def getList(self):
        return self._list if self._list is not None else []
'''

_FLATTEN_AFTER_PY = '''def _mciBuildNested(v):
    if isinstance(v, int):
        return NestedInteger(v)
    n = NestedInteger()
    for x in v:
        n.add(_mciBuildNested(x))
    return n


class Solution:
    def mciFlatten(self, s):
        parsed = _output_json.loads(s)
        lst = [_mciBuildNested(x) for x in parsed]
        it = NestedIterator(lst)
        out = []
        while it.hasNext():
            out.append(it.next())
        return out
'''

_NESTED_BEFORE_JS = '''function NestedInteger(value) {
    this._int = value === undefined ? null : value;
    this._list = null;
    this.isInteger = function () { return this._int !== null; };
    this.getInteger = function () { return this._int; };
    this.setInteger = function (value) { this._int = value; };
    this.add = function (elem) {
        if (this._list === null) this._list = [];
        this._list.push(elem);
    };
    this.getList = function () { return this._list === null ? [] : this._list; };
}
'''

_FLATTEN_AFTER_JS = '''function _mciBuildNested(v) {
    if (Array.isArray(v)) {
        const n = new NestedInteger();
        for (const x of v) n.add(_mciBuildNested(x));
        return n;
    }
    return new NestedInteger(v);
}

function mciFlatten(s) {
    const parsed = JSON.parse(s);
    const lst = parsed.map(_mciBuildNested);
    const it = new NestedIterator(lst);
    const out = [];
    while (it.hasNext()) out.push(it.next());
    return out;
}
'''

_NESTED_BEFORE_CPP = '''class NestedInteger {
    bool _is_int = false;
    int _val = 0;
    std::vector<NestedInteger> _list;
public:
    NestedInteger() {}
    NestedInteger(int value) : _is_int(true), _val(value) {}
    bool isInteger() const { return _is_int; }
    int getInteger() const { return _val; }
    void setInteger(int value) { _is_int = true; _val = value; _list.clear(); }
    void add(const NestedInteger& elem) { _is_int = false; _list.push_back(elem); }
    const std::vector<NestedInteger>& getList() const { return _list; }
};

static NestedInteger _mciBuildNestedCpp(const std::string& s, size_t& pos) {
    while (pos < s.size() && s[pos] == ' ') pos++;
    if (s[pos] == '[') {
        pos++;
        NestedInteger n;
        while (pos < s.size() && s[pos] != ']') {
            if (s[pos] == ',') { pos++; continue; }
            n.add(_mciBuildNestedCpp(s, pos));
        }
        pos++;
        return n;
    }
    bool neg = false;
    if (s[pos] == '-') { neg = true; pos++; }
    long long v = 0;
    while (pos < s.size() && s[pos] >= '0' && s[pos] <= '9') {
        v = v * 10 + (s[pos] - '0');
        pos++;
    }
    return NestedInteger(int(neg ? -v : v));
}
'''

_FLATTEN_AFTER_CPP = '''class Solution {
public:
    vector<int> mciFlatten(string s) {
        size_t pos = 0;
        NestedInteger root = _mciBuildNestedCpp(s, pos);
        NestedIterator it(const_cast<std::vector<NestedInteger>&>(root.getList()));
        vector<int> out;
        while (it.hasNext()) out.push_back(it.next());
        return out;
    }
};
'''

_NESTED_BEFORE_JAVA = '''class NestedInteger {
    private Integer _int;
    private java.util.List<NestedInteger> _list;
    NestedInteger() { _list = new java.util.ArrayList<>(); }
    NestedInteger(int value) { _int = value; }
    public boolean isInteger() { return _int != null; }
    public Integer getInteger() { return _int; }
    public void setInteger(int value) { _int = value; _list = null; }
    public void add(NestedInteger elem) { _list.add(elem); }
    public java.util.List<NestedInteger> getList() { return _list; }
}

class MciNestedParser {
    private final String s;
    private int pos = 0;
    MciNestedParser(String text) { s = text; }
    void skip() { while (pos < s.length() && s.charAt(pos) == ' ') pos++; }
    NestedInteger parseOne() {
        skip();
        if (s.charAt(pos) == '[') {
            pos++;
            NestedInteger n = new NestedInteger();
            while (pos < s.length() && s.charAt(pos) != ']') {
                if (s.charAt(pos) == ',') { pos++; continue; }
                n.add(parseOne());
            }
            pos++;
            return n;
        }
        boolean neg = false;
        if (s.charAt(pos) == '-') { neg = true; pos++; }
        long v = 0;
        while (pos < s.length() && Character.isDigit(s.charAt(pos))) {
            v = v * 10 + (s.charAt(pos) - '0');
            pos++;
        }
        return new NestedInteger((int)(neg ? -v : v));
    }
}
'''

_FLATTEN_AFTER_JAVA = '''class Solution {
    public int[] mciFlatten(String s) {
        MciNestedParser p = new MciNestedParser(s);
        NestedInteger root = p.parseOne();
        java.util.List<NestedInteger> lst = root.getList();
        NestedIterator it = new NestedIterator(lst);
        java.util.List<Integer> out = new java.util.ArrayList<>();
        while (it.hasNext()) out.add(it.next());
        int[] arr = new int[out.size()];
        for (int i = 0; i < arr.length; i++) arr[i] = out.get(i);
        return arr;
    }
}
'''

_NESTED_BEFORE_CS = '''public interface NestedInteger {
    bool IsInteger();
    int GetInteger();
    System.Collections.Generic.IList<NestedInteger> GetList();
}

class MciNInt : NestedInteger {
    private readonly int? _v;
    private readonly System.Collections.Generic.List<NestedInteger> _l;
    public MciNInt(int v) { _v = v; _l = null; }
    public MciNInt() { _v = null; _l = new System.Collections.Generic.List<NestedInteger>(); }
    public bool IsInteger() { return _v.HasValue; }
    public int GetInteger() { return _v.Value; }
    public System.Collections.Generic.IList<NestedInteger> GetList() { return _l; }
    public void Add(NestedInteger e) { _l.Add(e); }
}

class MciNestedParser {
    private readonly string _s;
    private int _pos;
    public MciNestedParser(string text) { _s = text; }
    public NestedInteger ParseOne() {
        while (_pos < _s.Length && _s[_pos] == ' ') _pos++;
        if (_s[_pos] == '[') {
            _pos++;
            MciNInt n = new MciNInt();
            while (_pos < _s.Length && _s[_pos] != ']') {
                if (_s[_pos] == ',') { _pos++; continue; }
                n.Add(ParseOne());
            }
            _pos++;
            return n;
        }
        bool neg = false;
        if (_s[_pos] == '-') { neg = true; _pos++; }
        long v = 0;
        while (_pos < _s.Length && char.IsDigit(_s[_pos])) {
            v = v * 10 + (_s[_pos] - '0');
            _pos++;
        }
        return new MciNInt((int)(neg ? -v : v));
    }
}
'''

_FLATTEN_AFTER_CS = '''public class Solution {
    public int[] MciFlatten(string s) {
        var root = (MciNInt)new MciNestedParser(s).ParseOne();
        var it = new NestedIterator(root.GetList());
        var mciOut = new System.Collections.Generic.List<int>();
        while (it.HasNext()) mciOut.Add(it.Next());
        return mciOut.ToArray();
    }
}
'''

_NESTED_BEFORE_GO = '''type NestedInteger struct {
    isInt bool
    val int
    list []*NestedInteger
}

func (n NestedInteger) IsInteger() bool { return n.isInt }

func (n NestedInteger) GetInteger() int { return n.val }

func (n NestedInteger) GetList() []*NestedInteger { return n.list }

func mciBuildNestedGo(v interface{}) *NestedInteger {
    switch t := v.(type) {
    case float64:
        return &NestedInteger{isInt: true, val: int(t)}
    case []interface{}:
        out := make([]*NestedInteger, 0, len(t))
        for _, x := range t {
            out = append(out, mciBuildNestedGo(x))
        }
        return &NestedInteger{isInt: false, list: out}
    }
    panic("bad nested value")
}
'''

_FLATTEN_AFTER_GO = '''func mciFlatten(s string) []int {
    var parsed interface{}
    if err := json.Unmarshal([]byte(s), &parsed); err != nil {
        panic(err)
    }
    root := mciBuildNestedGo(parsed).list
    it := Constructor(root)
    out := []int{}
    for it.HasNext() {
        out = append(out, it.Next())
    }
    return out
}
'''

_NESTED_BEFORE_RUST = '''#[allow(dead_code)]
pub enum NestedInteger {
    Int(i32),
    List(Vec<NestedInteger>),
}

fn mci_parse_nested(chars: &[u8], pos: &mut usize) -> NestedInteger {
    while *pos < chars.len() && chars[*pos] == b' ' {
        *pos += 1;
    }
    if chars[*pos] == b'[' {
        *pos += 1;
        let mut list = Vec::new();
        while *pos < chars.len() && chars[*pos] != b']' {
            if chars[*pos] == b',' {
                *pos += 1;
                continue;
            }
            list.push(mci_parse_nested(chars, pos));
        }
        *pos += 1;
        return NestedInteger::List(list);
    }
    let neg = chars[*pos] == b'-';
    if neg {
        *pos += 1;
    }
    let mut v: i64 = 0;
    while *pos < chars.len() && chars[*pos].is_ascii_digit() {
        v = v * 10 + (chars[*pos] - b'0') as i64;
        *pos += 1;
    }
    NestedInteger::Int((if neg { -v } else { v }) as i32)
}
'''

_FLATTEN_AFTER_RUST = '''#[allow(non_snake_case)]
impl Solution {
    pub fn mci_flatten(s: String) -> Vec<i32> {
        let chars: Vec<u8> = s.into_bytes();
        let mut pos = 0usize;
        let root = mci_parse_nested(&chars, &mut pos);
        let list = match root {
            NestedInteger::List(v) => v,
            NestedInteger::Int(_) => Vec::new(),
        };
        let mut it = NestedIterator::new(list);
        let mut out = Vec::new();
        while it.has_next() {
            out.push(it.next());
        }
        out
    }
}
'''

_NESTED_BEFORE_CJ = '''class NestedInteger {
    private var isInt: Bool
    private var val: Int64
    private var list: ArrayList<NestedInteger>
    public init() {
        isInt = false
        val = 0
        list = ArrayList<NestedInteger>()
    }
    public init(v: Int64) {
        isInt = true
        val = v
        list = ArrayList<NestedInteger>()
    }
    public func isInteger(): Bool {
        return isInt
    }
    public func getInteger(): Int64 {
        return val
    }
    public func getList(): ArrayList<NestedInteger> {
        return list
    }
    public func add(elem: NestedInteger): Unit {
        list.add(elem)
    }
}

func mciParseNested(s: String, pos: Int64): (NestedInteger, Int64) {
    var i = pos
    while (i < s.size) {
        let c = s[i]
        if (c == 32) {
            i += 1
        } else {
            break
        }
    }
    if (s[i] == 91) {
        i += 1
        let n = NestedInteger()
        while (i < s.size && s[i] != 93) {
            if (s[i] == 44) {
                i += 1
                continue
            }
            let (child, np) = mciParseNested(s, i)
            n.add(child)
            i = np
        }
        i += 1
        return (n, i)
    }
    let neg = s[i] == 45
    if (neg) {
        i += 1
    }
    var v: Int64 = 0
    while (i < s.size) {
        let c = s[i]
        if (c >= 48 && c <= 57) {
            v = v * 10 + Int64(c - 48)
            i += 1
        } else {
            break
        }
    }
    if (neg) {
        v = -v
    }
    return (NestedInteger(v), i)
}
'''

_FLATTEN_AFTER_CJ = '''class Solution {
    func mciFlatten(s: String): ArrayList<Int64> {
        let (root, _) = mciParseNested(s, 0)
        let it = NestedIterator(root.getList())
        let out = ArrayList<Int64>()
        while (it.hasNext()) {
            out.add(it.next())
        }
        return out
    }
}
'''

_NESTED_BEFORE_TS = '''class NestedInteger {
    private isInt: boolean;
    private val: number;
    private list: NestedInteger[];
    constructor(value?: number) {
        if (value === undefined) {
            this.isInt = false;
            this.list = [];
        } else {
            this.isInt = true;
            this.val = value;
            this.list = [];
        }
    }
    isInteger(): boolean { return this.isInt; }
    getInteger(): number { return this.val; }
    getList(): NestedInteger[] { return this.list; }
    add(elem: NestedInteger): void { this.isInt = false; this.list.push(elem); }
}

function _mciBuildNested(v: Object | null): NestedInteger {
    if (Array.isArray(v)) {
        const n = new NestedInteger();
        for (const x of v as Object[]) {
            n.add(_mciBuildNested(x));
        }
        return n;
    }
    return new NestedInteger(v as number);
}
'''

_FLATTEN_AFTER_TS = '''class Solution {
    mciFlatten(s: string): number[] {
        const parsed = JSON.parse(s);
        const lst: NestedInteger[] = [];
        for (const x of parsed as Object[]) {
            lst.push(_mciBuildNested(x));
        }
        const it = new NestedIterator(lst);
        const out: number[] = [];
        while (it.hasNext()) {
            out.push(it.next());
        }
        return out;
    }
}
'''

_NESTED_BEFORE_C = '''struct NestedInteger {
    int is_int;
    int val;
    struct NestedInteger** list;
    int list_size;
};

bool NestedIntegerIsInteger(struct NestedInteger* n) { return n->is_int; }

int NestedIntegerGetInteger(struct NestedInteger* n) { return n->val; }

struct NestedInteger** NestedIntegerGetList(struct NestedInteger* n) { return n->list; }

int NestedIntegerGetListSize(struct NestedInteger* n) { return n->list_size; }

static void mciNIntPush(struct NestedInteger* n, struct NestedInteger* e) {
    n->list = (struct NestedInteger**)realloc(n->list, sizeof(struct NestedInteger*) * (size_t)(n->list_size + 1));
    n->list[n->list_size] = e;
    n->list_size++;
}

static struct NestedInteger* mciNIntNew(int is_int, int val) {
    struct NestedInteger* n = (struct NestedInteger*)malloc(sizeof(struct NestedInteger));
    n->is_int = is_int;
    n->val = val;
    n->list = NULL;
    n->list_size = 0;
    return n;
}

static struct NestedInteger* mciParseNestedC(const char* s, int* pos) {
    while (s[*pos] == ' ') (*pos)++;
    if (s[*pos] == '[') {
        (*pos)++;
        struct NestedInteger* n = mciNIntNew(0, 0);
        while (s[*pos] && s[*pos] != ']') {
            if (s[*pos] == ',') { (*pos)++; continue; }
            mciNIntPush(n, mciParseNestedC(s, pos));
        }
        (*pos)++;
        return n;
    }
    int neg = 0;
    if (s[*pos] == '-') { neg = 1; (*pos)++; }
    long long v = 0;
    while (s[*pos] >= '0' && s[*pos] <= '9') {
        v = v * 10 + (s[*pos] - '0');
        (*pos)++;
    }
    return mciNIntNew(1, (int)(neg ? -v : v));
}
'''

_FLATTEN_AFTER_C = '''int* mci_flatten(const char* s, int* returnSize) {
    int pos = 0;
    struct NestedInteger* root = mciParseNestedC(s, &pos);
    struct NestedIterator* it = nestedIterCreate(NestedIntegerGetList(root), NestedIntegerGetListSize(root));
    int cap = 64;
    int* out = (int*)malloc(sizeof(int) * cap);
    int cnt = 0;
    while (nestedIterHasNext(it)) {
        if (cnt == cap) {
            cap *= 2;
            out = (int*)realloc(out, sizeof(int) * cap);
        }
        out[cnt++] = nestedIterNext(it);
    }
    *returnSize = cnt;
    return out;
}
'''


# --------------------------------------------------------------------------
# q385 Mini Parser and q449 BST Codec (both: JSON-in, canonical-JSON-out)
# --------------------------------------------------------------------------

_DUMPS_PY = '''def _mciDumpsNested(n):
    if n.isInteger():
        return str(n.getInteger())
    parts = [_mciDumpsNested(x) for x in n.getList()]
    return '[' + ','.join(parts) + ']'


class Solution:
    def mciNestedJson(self, s):
        r = MciSubject().deserialize(s)
        return _mciDumpsNested(r)
'''

_DUMPS_JS = '''function _mciDumpsNested(n) {
    if (n.isInteger()) return String(n.getInteger());
    const parts = [];
    for (const x of n.getList()) parts.push(_mciDumpsNested(x));
    return '[' + parts.join(',') + ']';
}

function mciNestedJson(s) {
    const r = deserialize(s);
    return _mciDumpsNested(r);
}
'''

_DUMPS_CPP = '''static std::string _mciDumpsCpp(const NestedInteger& n) {
    if (n.isInteger()) return std::to_string(n.getInteger());
    std::string out = "[";
    bool first = true;
    for (const auto& x : n.getList()) {
        if (!first) out += ",";
        first = false;
        out += _mciDumpsCpp(x);
    }
    out += "]";
    return out;
}

class Solution {
public:
    std::string mciNestedJson(std::string s) {
        NestedInteger r = MciSubject().deserialize(s);
        return _mciDumpsCpp(r);
    }
};
'''

_DUMPS_JAVA = '''class Solution {
    public String mciNestedJson(String s) {
        NestedInteger r = new MciSubject().deserialize(s);
        return mciDumps(r);
    }
    static String mciDumps(NestedInteger n) {
        if (n.isInteger()) return String.valueOf(n.getInteger());
        StringBuilder sb = new StringBuilder("[");
        java.util.List<NestedInteger> l = n.getList();
        for (int i = 0; i < l.size(); i++) {
            if (i > 0) sb.append(',');
            sb.append(mciDumps(l.get(i)));
        }
        sb.append(']');
        return sb.toString();
    }
}
'''

_NESTED_CLASS_CS = '''public class NestedInteger {
    private readonly int? _v;
    private readonly System.Collections.Generic.List<NestedInteger> _l;
    public NestedInteger() { _v = null; _l = new System.Collections.Generic.List<NestedInteger>(); }
    public NestedInteger(int value) { _v = value; _l = null; }
    public bool IsInteger() { return _v.HasValue; }
    public int GetInteger() { return _v.Value; }
    public void SetInteger(int value) { }
    public void Add(NestedInteger ni) { if (_l != null) _l.Add(ni); }
    public System.Collections.Generic.IList<NestedInteger> GetList() {
        return _l != null ? _l : new System.Collections.Generic.List<NestedInteger>();
    }
}
'''

_DUMPS_CS = '''public class Solution {
    public string MciNestedJson(string s) {
        NestedInteger r = new MciSubject().Deserialize(s);
        return MciDumps(r);
    }
    static string MciDumps(NestedInteger n) {
        if (n.IsInteger()) return n.GetInteger().ToString();
        var parts = new System.Collections.Generic.List<string>();
        foreach (var x in n.GetList()) parts.Add(MciDumps(x));
        return "[" + string.Join(",", parts) + "]";
    }
}
'''

_DUMPS_GO = '''func mciDumpsGo(n *NestedInteger) string {
    if n.IsInteger() {
        return strconv.Itoa(n.GetInteger())
    }
    parts := make([]string, 0, len(n.GetList()))
    for _, x := range n.GetList() {
        parts = append(parts, mciDumpsGo(x))
    }
    return "[" + strings.Join(parts, ",") + "]"
}

func mciNestedJson(s string) string {
    r := deserialize(s)
    return mciDumpsGo(r)
}
'''

_DUMPS_RUST = '''fn mci_dumps_nested(n: &NestedInteger) -> String {
    match n {
        NestedInteger::Int(v) => v.to_string(),
        NestedInteger::List(l) => {
            let parts: Vec<String> = l.iter().map(mci_dumps_nested).collect();
            format!("[{}]", parts.join(","))
        }
    }
}

#[allow(non_snake_case)]
impl Solution {
    pub fn mci_nested_json(s: String) -> String {
        let r = Solution::deserialize(s);
        mci_dumps_nested(&r)
    }
}
'''

_DUMPS_CJ = '''func mciDumpsNested(n: NestedInteger): String {
    if (n.isInteger()) {
        return n.getInteger().toString()
    }
    let sb = StringBuilder()
    sb.append("[")
    let list = n.getList()
    for (i in 0..list.size) {
        if (i > 0) {
            sb.append(",")
        }
        sb.append(mciDumpsNested(list[i]))
    }
    sb.append("]")
    return sb.toString()
}

class Solution {
    func mciNestedJson(s: String): String {
        let r = MciSubject().deserialize(s)
        return mciDumpsNested(r)
    }
}
'''

_DUMPS_TS = '''function _mciDumpsNestedJson(n: NestedInteger): string {
    if (n.isInteger()) {
        return n.getInteger().toString();
    }
    const parts: string[] = [];
    for (const x of n.getList()) {
        parts.push(_mciDumpsNestedJson(x));
    }
    return '[' + parts.join(',') + ']';
}

class Solution {
    mciNestedJson(s: string): string {
        const r = new MciSubject().deserialize(s);
        return _mciDumpsNestedJson(r);
    }
}
'''

_NESTED_FULL_C = '''struct NestedInteger {
    int is_int;
    int val;
    struct NestedInteger** list;
    int list_size;
};

bool NestedIntegerIsInteger(struct NestedInteger* n) { return n->is_int; }

int NestedIntegerGetInteger(struct NestedInteger* n) { return n->val; }

struct NestedInteger** NestedIntegerGetList(struct NestedInteger* n) { return n->list; }

int NestedIntegerGetListSize(struct NestedInteger* n) { return n->list_size; }

struct NestedInteger* NestedIntegerInit(void) {
    struct NestedInteger* n = (struct NestedInteger*)malloc(sizeof(struct NestedInteger));
    n->is_int = 0;
    n->val = 0;
    n->list = NULL;
    n->list_size = 0;
    return n;
}

void NestedIntegerSetInteger(struct NestedInteger* ni, int value) {
    ni->is_int = 1;
    ni->val = value;
}

static void mciNIntPush(struct NestedInteger* n, struct NestedInteger* e) {
    n->list = (struct NestedInteger**)realloc(n->list, sizeof(struct NestedInteger*) * (size_t)(n->list_size + 1));
    n->list[n->list_size] = e;
    n->list_size++;
}

void NestedIntegerAdd(struct NestedInteger* ni, struct NestedInteger* elem) {
    mciNIntPush(ni, elem);
}

static int mciDumpsC(const struct NestedInteger* n, char* out, int pos) {
    if (n->is_int) {
        return sprintf(out + pos, "%d", n->val);
    }
    int wrote = 0;
    out[pos + wrote] = '[';
    wrote++;
    for (int i = 0; i < n->list_size; i++) {
        if (i) {
            out[pos + wrote] = ',';
            wrote++;
        }
        wrote += mciDumpsC(n->list[i], out, pos + wrote);
    }
    out[pos + wrote] = ']';
    wrote++;
    return wrote;
}

static int mciDumpsLen(const struct NestedInteger* n) {
    if (n->is_int) {
        char buf[16];
        return sprintf(buf, "%d", n->val);
    }
    int len = 2;
    for (int i = 0; i < n->list_size; i++) {
        if (i) len++;
        len += mciDumpsLen(n->list[i]);
    }
    return len;
}

struct NestedInteger* mciParseNestedC(const char* s, int* pos) {
    while (s[*pos] == ' ') (*pos)++;
    struct NestedInteger* n = NestedIntegerInit();
    if (s[*pos] == '[') {
        (*pos)++;
        while (s[*pos] != ']') {
            if (s[*pos] == ',') { (*pos)++; continue; }
            struct NestedInteger* child = mciParseNestedC(s, pos);
            NestedIntegerAdd(n, child);
            while (s[*pos] == ' ') (*pos)++;
        }
        (*pos)++;
        return n;
    }
    int negc = 0;
    if (s[*pos] == '-') { negc = 1; (*pos)++; }
    int valc = 0;
    while (s[*pos] >= '0' && s[*pos] <= '9') { valc = valc * 10 + (s[*pos] - '0'); (*pos)++; }
    NestedIntegerSetInteger(n, negc ? -valc : valc);
    return n;
}

char* mci_nested_json(const char* s) {
    int npos = 0;
    struct NestedInteger* r = mciParseNestedC((char*)s, &npos);
    int len = mciDumpsLen(r);
    char* out = (char*)malloc((size_t)len + 1);
    mciDumpsC(r, out, 0);
    out[len] = 0;
    return out;
}
'''

_TN_PY = '''class TreeNode:
    def __init__(self, x):
        self.val = x
        self.left = None
        self.right = None
'''

_TN_JS = '''function TreeNode(val) {
    this.val = val;
    this.left = this.right = null;
}
'''

_TN_CPP = '''struct TreeNode {
    int val;
    TreeNode *left;
    TreeNode *right;
    TreeNode(int x) : val(x), left(nullptr), right(nullptr) {}
};
'''

_TN_JAVA = '''class TreeNode {
    int val;
    TreeNode left;
    TreeNode right;
    TreeNode(int x) { val = x; }
}
'''

_TN_CS = '''public class TreeNode {
    public int val;
    public TreeNode left;
    public TreeNode right;
    public TreeNode(int x) { val = x; }
}
'''

_TN_GO = '''type TreeNode struct {
    Val int
    Left *TreeNode
    Right *TreeNode
}
'''

_TN_RUST = '''#[allow(dead_code)]
pub struct TreeNode {
    pub val: i32,
    pub left: Option<std::rc::Rc<std::cell::RefCell<TreeNode>>>,
    pub right: Option<std::rc::Rc<std::cell::RefCell<TreeNode>>>,
}
#[allow(dead_code)]
impl TreeNode {
    pub fn new(val: i32) -> Self {
        TreeNode { val, left: None, right: None }
    }
}
'''

_TN_CJ = '''class TreeNode {
    public var val: Int64
    public var left: ?TreeNode
    public var right: ?TreeNode
    public init(x: Int64) {
        this.val = x
        left = None
        right = None
    }
}
'''

_TN_TS = '''class TreeNode {
    val: number;
    left: TreeNode | null;
    right: TreeNode | null;
    constructor(x: number) {
        this.val = x;
        this.left = null;
        this.right = null;
    }
}
'''

_TN_C = '''struct TreeNode {
    int val;
    struct TreeNode *left;
    struct TreeNode *right;
};
'''

_CODEC_AFTER_PY = '''def _mciBuildTree(vals):
    if not vals or vals[0] is None:
        return None
    root = TreeNode(vals[0])
    todo = deque([root])
    i = 1
    while todo and i < len(vals):
        node = todo.popleft()
        if i < len(vals) and vals[i] is not None:
            node.left = TreeNode(vals[i])
            todo.append(node.left)
        i += 1
        if i < len(vals) and vals[i] is not None:
            node.right = TreeNode(vals[i])
            todo.append(node.right)
        i += 1
    return root


def _mciLevel(root):
    out = []
    todo = deque([root])
    while todo:
        t = todo.popleft()
        out.append(t.val if t is not None else None)
        if t is not None:
            todo.append(t.left)
            todo.append(t.right)
    while out and out[-1] is None:
        out.pop()
    return '[' + ','.join('null' if v is None else str(v) for v in out) + ']'


class Solution:
    def mciCodec(self, s):
        vals = _output_json.loads(s)
        root = _mciBuildTree(vals)
        ser = Codec()
        data = ser.serialize(root)
        t2 = ser.deserialize(data)
        return _mciLevel(t2)
'''

_CODEC_AFTER_JS = '''function _mciBuildTree(vals) {
    if (!vals.length || vals[0] === null) return null;
    const root = new TreeNode(vals[0]);
    const todo = [root];
    let i = 1;
    while (todo.length && i < vals.length) {
        const node = todo.shift();
        if (i < vals.length && vals[i] !== null) { node.left = new TreeNode(vals[i]); todo.push(node.left); }
        i++;
        if (i < vals.length && vals[i] !== null) { node.right = new TreeNode(vals[i]); todo.push(node.right); }
        i++;
    }
    return root;
}

function _mciLevel(root) {
    const out = [];
    const todo = [root];
    while (todo.length) {
        const t = todo.shift();
        out.push(t === null ? null : t.val);
        if (t !== null) { todo.push(t.left); todo.push(t.right); }
    }
    while (out.length && out[out.length - 1] === null) out.pop();
    return '[' + out.map(v => v === null ? 'null' : String(v)).join(',') + ']';
}

function mciCodec(s) {
    const vals = JSON.parse(s);
    const root = _mciBuildTree(vals);
    const data = serialize(root);
    const t2 = deserialize(data);
    return _mciLevel(t2);
}
'''

_CODEC_AFTER_CPP = '''class Solution {
public:
    std::string mciCodec(std::string s) {
        std::vector<std::pair<bool,int>> vals;
        size_t pos = 0;
        while (pos < s.size() && s[pos] != '[') pos++;
        pos++;
        while (pos < s.size() && s[pos] != ']') {
            if (s[pos] == ',') { pos++; continue; }
            if (s.compare(pos, 4, "null") == 0) {
                vals.push_back({false, 0});
                pos += 4;
            } else {
                bool neg = false;
                if (s[pos] == '-') { neg = true; pos++; }
                long long v = 0;
                while (pos < s.size() && s[pos] >= '0' && s[pos] <= '9') {
                    v = v * 10 + (s[pos] - '0');
                    pos++;
                }
                vals.push_back({true, int(neg ? -v : v)});
            }
        }
        TreeNode* root = nullptr;
        std::vector<TreeNode*> todo;
        if (!vals.empty() && vals[0].first) {
            root = new TreeNode(vals[0].second);
            todo.push_back(root);
        }
        size_t i = 1;
        while (!todo.empty() && i < vals.size()) {
            TreeNode* node = todo.front();
            todo.erase(todo.begin());
            if (i < vals.size() && vals[i].first) { node->left = new TreeNode(vals[i].second); todo.push_back(node->left); }
            i++;
            if (i < vals.size() && vals[i].first) { node->right = new TreeNode(vals[i].second); todo.push_back(node->right); }
            i++;
        }
        Codec ser;
        std::string data = ser.serialize(root);
        TreeNode* t2 = ser.deserialize(data);
        std::vector<std::pair<bool,int>> out;
        std::vector<TreeNode*> walk;
        walk.push_back(t2);
        while (!walk.empty()) {
            TreeNode* t = walk.front();
            walk.erase(walk.begin());
            if (t) {
                out.push_back({true, t->val});
                walk.push_back(t->left);
                walk.push_back(t->right);
            } else {
                out.push_back({false, 0});
            }
        }
        while (!out.empty() && !out.back().first) out.pop_back();
        std::string res = "[";
        for (size_t k = 0; k < out.size(); k++) {
            if (k) res += ",";
            if (out[k].first) res += std::to_string(out[k].second);
            else res += "null";
        }
        res += "]";
        return res;
    }
};
'''

_CODEC_AFTER_JAVA = '''class Solution {
    public String mciCodec(String s) {
        java.util.List<int[]> vals = new java.util.ArrayList<>();
        int[] has = new int[1];
        java.util.List<Integer> raw = new java.util.ArrayList<>();
        java.util.List<Boolean> rawHas = new java.util.ArrayList<>();
        int pos = 0;
        while (pos < s.length() && s.charAt(pos) != '[') pos++;
        pos++;
        while (pos < s.length() && s.charAt(pos) != ']') {
            if (s.charAt(pos) == ',') { pos++; continue; }
            if (s.regionMatches(pos, "null", 0, 4)) {
                rawHas.add(false); raw.add(0); pos += 4;
            } else {
                boolean neg = false;
                if (s.charAt(pos) == '-') { neg = true; pos++; }
                long v = 0;
                while (pos < s.length() && Character.isDigit(s.charAt(pos))) {
                    v = v * 10 + (s.charAt(pos) - '0'); pos++;
                }
                rawHas.add(true); raw.add((int)(neg ? -v : v));
            }
        }
        TreeNode root = null;
        java.util.ArrayDeque<TreeNode> todo = new java.util.ArrayDeque<>();
        if (!raw.isEmpty() && rawHas.get(0)) {
            root = new TreeNode(raw.get(0));
            todo.add(root);
        }
        int i = 1;
        while (!todo.isEmpty() && i < raw.size()) {
            TreeNode node = todo.poll();
            if (i < raw.size() && rawHas.get(i)) { node.left = new TreeNode(raw.get(i)); todo.add(node.left); }
            i++;
            if (i < raw.size() && rawHas.get(i)) { node.right = new TreeNode(raw.get(i)); todo.add(node.right); }
            i++;
        }
        Codec ser = new Codec();
        String data = ser.serialize(root);
        TreeNode t2 = ser.deserialize(data);
        java.util.List<String> out = new java.util.ArrayList<>();
        java.util.LinkedList<TreeNode> walk = new java.util.LinkedList<>();
        walk.add(t2);
        while (!walk.isEmpty()) {
            TreeNode t = walk.poll();
            if (t != null) {
                out.add(String.valueOf(t.val));
                walk.add(t.left);
                walk.add(t.right);
            } else {
                out.add(null);
            }
        }
        while (!out.isEmpty() && out.get(out.size() - 1) == null) out.remove(out.size() - 1);
        StringBuilder sb = new StringBuilder("[");
        for (int k = 0; k < out.size(); k++) {
            if (k > 0) sb.append(',');
            sb.append(out.get(k));
        }
        sb.append(']');
        return sb.toString();
    }
}
'''

_CODEC_AFTER_CS = '''public class Solution {
    public string MciCodec(string s) {
        var rawHas = new System.Collections.Generic.List<bool>();
        var raw = new System.Collections.Generic.List<int>();
        int pos = 0;
        while (pos < s.Length && s[pos] != '[') pos++;
        pos++;
        while (pos < s.Length && s[pos] != ']') {
            if (s[pos] == ',') { pos++; continue; }
            if (pos + 4 <= s.Length && s.Substring(pos, 4) == "null") {
                rawHas.Add(false); raw.Add(0); pos += 4;
            } else {
                bool neg = false;
                if (s[pos] == '-') { neg = true; pos++; }
                long v = 0;
                while (pos < s.Length && char.IsDigit(s[pos])) {
                    v = v * 10 + (s[pos] - '0'); pos++;
                }
                rawHas.Add(true); raw.Add((int)(neg ? -v : v));
            }
        }
        TreeNode root = null;
        var todo = new System.Collections.Generic.Queue<TreeNode>();
        if (rawHas.Count > 0 && rawHas[0]) {
            root = new TreeNode(raw[0]);
            todo.Enqueue(root);
        }
        int i = 1;
        while (todo.Count > 0 && i < raw.Count) {
            var node = todo.Dequeue();
            if (i < raw.Count && rawHas[i]) { node.left = new TreeNode(raw[i]); todo.Enqueue(node.left); }
            i++;
            if (i < raw.Count && rawHas[i]) { node.right = new TreeNode(raw[i]); todo.Enqueue(node.right); }
            i++;
        }
        var ser = new Codec();
        string data = ser.serialize(root);
        TreeNode t2 = ser.deserialize(data);
        var outVals = new System.Collections.Generic.List<string>();
        var walk = new System.Collections.Generic.Queue<TreeNode>();
        walk.Enqueue(t2);
        while (walk.Count > 0) {
            var t = walk.Dequeue();
            if (t != null) {
                outVals.Add(t.val.ToString());
                walk.Enqueue(t.left);
                walk.Enqueue(t.right);
            } else {
                outVals.Add("null");
            }
        }
        while (outVals.Count > 0 && outVals[outVals.Count - 1] == "null") outVals.RemoveAt(outVals.Count - 1);
        return "[" + string.Join(",", outVals) + "]";
    }
}
'''

_CODEC_AFTER_GO = '''func mciCodec(s string) string {
    var parsed interface{}
    if err := json.Unmarshal([]byte(s), &parsed); err != nil {
        panic(err)
    }
    raw := parsed.([]interface{})
    var root *TreeNode
    var todo []*TreeNode
    if len(raw) > 0 && raw[0] != nil {
        root = &TreeNode{Val: int(raw[0].(float64))}
        todo = append(todo, root)
    }
    i := 1
    for len(todo) > 0 && i < len(raw) {
        node := todo[0]
        todo = todo[1:]
        if i < len(raw) && raw[i] != nil {
            node.Left = &TreeNode{Val: int(raw[i].(float64))}
            todo = append(todo, node.Left)
        }
        i++
        if i < len(raw) && raw[i] != nil {
            node.Right = &TreeNode{Val: int(raw[i].(float64))}
            todo = append(todo, node.Right)
        }
        i++
    }
    c := Constructor()
    data := c.serialize(root)
    t2 := c.deserialize(data)
    var out []string
    walk := []*TreeNode{t2}
    for len(walk) > 0 {
        t := walk[0]
        walk = walk[1:]
        if t != nil {
            out = append(out, strconv.Itoa(t.Val))
            walk = append(walk, t.Left, t.Right)
        } else {
            out = append(out, "null")
        }
    }
    for len(out) > 0 && out[len(out)-1] == "null" {
        out = out[:len(out)-1]
    }
    return "[" + strings.Join(out, ",") + "]"
}
'''

_CODEC_AFTER_RUST = '''fn mci_parse_level(s: &str) -> Vec<Option<i32>> {
    let b = s.as_bytes();
    let mut out = Vec::new();
    let mut pos = 0usize;
    while pos < b.len() && b[pos] != b'[' {
        pos += 1;
    }
    pos += 1;
    while pos < b.len() && b[pos] != b']' {
        if b[pos] == b',' {
            pos += 1;
            continue;
        }
        if b[pos] == b'n' {
            out.push(None);
            pos += 4;
        } else {
            let neg = b[pos] == b'-';
            if neg {
                pos += 1;
            }
            let mut v: i64 = 0;
            while pos < b.len() && b[pos].is_ascii_digit() {
                v = v * 10 + (b[pos] - b'0') as i64;
                pos += 1;
            }
            out.push(Some((if neg { -v } else { v }) as i32));
        }
    }
    out
}

type MciTn = Option<std::rc::Rc<std::cell::RefCell<TreeNode>>>;

fn mci_build(vals: &[Option<i32>]) -> MciTn {
    if vals.is_empty() || vals[0].is_none() {
        return None;
    }
    let root = std::rc::Rc::new(std::cell::RefCell::new(TreeNode::new(vals[0].unwrap())));
    let mut todo = std::collections::VecDeque::new();
    todo.push_back(root.clone());
    let mut i = 1usize;
    while !todo.is_empty() && i < vals.len() {
        let node = todo.pop_front().unwrap();
        if i < vals.len() {
            if let Some(v) = vals[i] {
                let c = std::rc::Rc::new(std::cell::RefCell::new(TreeNode::new(v)));
                node.borrow_mut().left = Some(c.clone());
                todo.push_back(c);
            }
        }
        i += 1;
        if i < vals.len() {
            if let Some(v) = vals[i] {
                let c = std::rc::Rc::new(std::cell::RefCell::new(TreeNode::new(v)));
                node.borrow_mut().right = Some(c.clone());
                todo.push_back(c);
            }
        }
        i += 1;
    }
    Some(root)
}

#[allow(non_snake_case)]
impl Solution {
    pub fn mci_codec(s: String) -> String {
        let vals = mci_parse_level(&s);
        let root = mci_build(&vals);
        let mut c = Codec::new();
        let data = c.serialize(root);
        let t2 = c.deserialize(data);
        let mut out: Vec<String> = Vec::new();
        let mut walk = std::collections::VecDeque::new();
        walk.push_back(t2);
        while let Some(t) = walk.pop_front() {
            match t {
                Some(n) => {
                    out.push(n.borrow().val.to_string());
                    walk.push_back(n.borrow().left.clone());
                    walk.push_back(n.borrow().right.clone());
                }
                None => out.push("null".to_string()),
            }
        }
        while let Some(last) = out.last() {
            if last == "null" {
                out.pop();
            } else {
                break;
            }
        }
        format!("[{}]", out.join(","))
    }
}
'''

_CODEC_AFTER_CJ = '''
func mciBuildTreeCJ(s: String): ?TreeNode {
    let raw = ArrayList<(Bool, Int64)>()
    var i = 0
    while (i < s.size && s[i] != 91) {
        i += 1
    }
    i += 1
    while (i < s.size && s[i] != 93) {
        if (s[i] == 44) {
            i += 1
            continue
        }
        if (s[i] == 110) {
            raw.add((false, 0))
            i += 4
        } else {
            let neg = s[i] == 45
            if (neg) {
                i += 1
            }
            var v: Int64 = 0
            while (i < s.size) {
                let c = s[i]
                if (c >= 48 && c <= 57) {
                    v = v * 10 + Int64(c - 48)
                    i += 1
                } else {
                    break
                }
            }
            if (neg) {
                v = -v
            }
            raw.add((true, v))
        }
    }
    if (raw.size == 0) {
        return None
    }
    let (h0, v0) = raw[0]
    if (!h0) {
        return None
    }
    let root = TreeNode(v0)
    let todo = ArrayList<TreeNode>()
    todo.add(root)
    var qh: Int64 = 0
    var k = 1
    while (qh < todo.size && k < raw.size) {
        let node = todo[qh]
        qh += 1
        if (k < raw.size) {
            let (h, v) = raw[k]
            if (h) {
                node.left = TreeNode(v)
                todo.add(node.left.getOrThrow())
            }
        }
        k += 1
        if (k < raw.size) {
            let (h2, v2) = raw[k]
            if (h2) {
                node.right = TreeNode(v2)
                todo.add(node.right.getOrThrow())
            }
        }
        k += 1
    }
    return root
}

func mciLevelCJ(t0: ?TreeNode): String {
    let out = ArrayList<String>()
    let walk = ArrayList<?TreeNode>()
    walk.add(t0)
    var qh: Int64 = 0
    while (qh < walk.size) {
        let t = walk[qh]
        qh += 1
        match (t) {
            case Some(n) =>
                out.add(n.val.toString())
                walk.add(n.left)
                walk.add(n.right)
            case None =>
                out.add("null")
        }
    }
    var last: Int64 = out.size - 1
    while (last >= 0 && out[last] == "null") {
        last -= 1
    }
    let sb = StringBuilder()
    sb.append("[")
    for (i in 0..(last + 1)) {
        if (i > 0) {
            sb.append(",")
        }
        sb.append(out[i])
    }
    sb.append("]")
    return sb.toString()
}

class Solution {
    func mciCodec(s: String): String {
        let root = mciBuildTreeCJ(s)
        let ser = Codec()
        let data = ser.serialize(root)
        let t2 = ser.deserialize(data)
        return mciLevelCJ(t2)
    }
}
'''

_CODEC_AFTER_TS = '''function _mciBuildTreeTs(vals: Object[]): TreeNode | null {
    if (vals.length === 0 || vals[0] === null) return null;
    const root = new TreeNode(vals[0] as number);
    const todo: TreeNode[] = [root];
    let i = 1;
    while (todo.length > 0 && i < vals.length) {
        const node = todo.shift()!;
        if (i < vals.length && vals[i] !== null) {
            node.left = new TreeNode(vals[i] as number);
            todo.push(node.left);
        }
        i++;
        if (i < vals.length && vals[i] !== null) {
            node.right = new TreeNode(vals[i] as number);
            todo.push(node.right);
        }
        i++;
    }
    return root;
}

function _mciLevelTs(root: TreeNode | null): string {
    const out: string[] = [];
    const todo: (TreeNode | null)[] = [root];
    while (todo.length > 0) {
        const t = todo.shift()!;
        if (t !== null) {
            out.push(t.val.toString());
            todo.push(t.left);
            todo.push(t.right);
        } else {
            out.push('null');
        }
    }
    while (out.length > 0 && out[out.length - 1] === 'null') out.pop();
    return '[' + out.join(',') + ']';
}

class Solution {
    mciCodec(s: string): string {
        const vals = JSON.parse(s) as Object[];
        const root = _mciBuildTreeTs(vals);
        const ser = new Codec();
        const data = ser.serialize(root);
        const t2 = ser.deserialize(data);
        return _mciLevelTs(t2);
    }
}
'''

_CODEC_AFTER_C = '''
#define MCI_LEVEL_CAP 512

static int mciParseLevelC(const char* s, int* has, int* vals) {
    int n = 0;
    int pos = 0;
    while (s[pos] && s[pos] != '[') pos++;
    pos++;
    while (s[pos] && s[pos] != ']') {
        if (s[pos] == ',') { pos++; continue; }
        if (s[pos] == 'n') {
            has[n] = 0; vals[n] = 0; n++; pos += 4;
        } else {
            int neg = 0;
            if (s[pos] == '-') { neg = 1; pos++; }
            long long v = 0;
            while (s[pos] >= '0' && s[pos] <= '9') { v = v * 10 + (s[pos] - '0'); pos++; }
            has[n] = 1; vals[n] = (int)(neg ? -v : v); n++;
        }
    }
    return n;
}

static struct TreeNode* mciBuildTreeC(const int* has, const int* vals, int n) {
    if (n <= 0 || !has[0]) return NULL;
    struct TreeNode* root = (struct TreeNode*)malloc(sizeof(struct TreeNode));
    root->val = vals[0];
    root->left = root->right = NULL;
    struct TreeNode* queue[MCI_LEVEL_CAP];
    int qh = 0, qt = 0;
    queue[qt++] = root;
    int i = 1;
    while (qh < qt && i < n) {
        struct TreeNode* node = queue[qh++];
        if (i < n && has[i]) {
            struct TreeNode* c = (struct TreeNode*)malloc(sizeof(struct TreeNode));
            c->val = vals[i]; c->left = c->right = NULL;
            node->left = c;
            queue[qt++] = c;
        }
        i++;
        if (i < n && has[i]) {
            struct TreeNode* c = (struct TreeNode*)malloc(sizeof(struct TreeNode));
            c->val = vals[i]; c->left = c->right = NULL;
            node->right = c;
            queue[qt++] = c;
        }
        i++;
    }
    return root;
}

char* mci_codec(char* s) {
    int has[MCI_LEVEL_CAP];
    int vals[MCI_LEVEL_CAP];
    int n = mciParseLevelC(s, has, vals);
    struct TreeNode* root = mciBuildTreeC(has, vals, n);
    char* data = serialize(root);
    struct TreeNode* t2 = deserialize(data);
    int outHas[MCI_LEVEL_CAP * 2];
    int outVals[MCI_LEVEL_CAP * 2];
    int m = 0;
    struct TreeNode* queue[MCI_LEVEL_CAP * 2];
    int qh = 0, qt = 0;
    queue[qt++] = t2;
    while (qh < qt) {
        struct TreeNode* t = queue[qh++];
        if (t) {
            outHas[m] = 1; outVals[m] = t->val; m++;
            queue[qt++] = t->left;
            queue[qt++] = t->right;
        } else {
            outHas[m] = 0; outVals[m] = 0; m++;
        }
    }
    while (m > 0 && !outHas[m - 1]) m--;
    char buf[16 * MCI_LEVEL_CAP * 2];
    int len = 0;
    buf[len++] = '[';
    for (int k = 0; k < m; k++) {
        if (k) buf[len++] = ',';
        if (outHas[k]) {
            len += sprintf(buf + len, "%d", outVals[k]);
        } else {
            buf[len++] = 'n'; buf[len++] = 'u'; buf[len++] = 'l'; buf[len++] = 'l';
        }
    }
    buf[len++] = ']';
    buf[len] = 0;
    char* out = (char*)malloc((size_t)len + 1);
    memcpy(out, buf, (size_t)len + 1);
    return out;
}
'''

_RAND_BEFORE_PY = '''_mci_state = 0


def rand7():
    global _mci_state
    _mci_state = (_mci_state * 48271) % 2147483647
    return 1 + ((_mci_state >> 16) % 7)


class Solution:
    def mciRand10Seq(self, n, seed):
        global _mci_state
        _mci_state = (seed % 2147483646) + 1
        out = []
        for _ in range(n):
            out.append(MciSubject().rand10())
        return out
'''

_RAND_BEFORE_JS = '''let _mciState = 0;
function rand7() {
    _mciState = (_mciState * 48271) % 2147483647;
    return 1 + (Math.floor(_mciState / 65536) % 7);
}
function mciRand10Seq(n, seed) {
    _mciState = (seed % 2147483646) + 1;
    const out = [];
    for (let i = 0; i < n; i++) out.push(rand10());
    return out;
}
'''

_RAND_BEFORE_CPP = '''static long long _mci_state = 0;

int rand7() {
    _mci_state = (_mci_state * 48271) % 2147483647LL;
    return 1 + (int)((_mci_state >> 16) % 7);
}

class Solution {
public:
    std::vector<int> mciRand10Seq(int n, int seed) {
        _mci_state = (seed % 2147483646LL) + 1;
        std::vector<int> out;
        for (int i = 0; i < n; i++) out.push_back(MciSubject().rand10());
        return out;
    }
};
'''

_RAND_BEFORE_JAVA = '''class SolBase {
    static long _mciState = 0;
    public static int rand7() {
        _mciState = (_mciState * 48271L) % 2147483647L;
        return 1 + (int)((_mciState >> 16) % 7);
    }
}

class Solution {
    public int[] mciRand10Seq(int n, int seed) {
        SolBase._mciState = (seed % 2147483646L) + 1;
        int[] out = new int[n];
        for (int i = 0; i < n; i++) out[i] = new MciSubject().rand10();
        return out;
    }
}
'''

_RAND_BEFORE_CS = '''public class SolBase {
    public static long _MciState = 0;
    protected static int Rand7() {
        _MciState = (_MciState * 48271L) % 2147483647L;
        return 1 + (int)((_MciState >> 16) % 7);
    }
}

public class Solution {
    public int[] MciRand10Seq(int n, int seed) {
        SolBase._MciState = (seed % 2147483646L) + 1;
        int[] mciOut = new int[n];
        for (int i = 0; i < n; i++) mciOut[i] = new MciSubject().Rand10();
        return mciOut;
    }
}
'''

_RAND_BEFORE_GO = '''var _mciState int64 = 0

func rand7() int {
    _mciState = (_mciState * 48271) % 2147483647
    return 1 + int((_mciState>>16)%7)
}

func mciRand10Seq(n, seed int) []int {
    _mciState = int64(seed%2147483646 + 1)
    out := make([]int, 0, n)
    for i := 0; i < n; i++ {
        out = append(out, rand10())
    }
    return out
}
'''

_RAND_BEFORE_RUST = '''static mut _mci_state: i64 = 0;

fn rand7() -> i32 {
    unsafe {
        _mci_state = (_mci_state * 48271) % 2147483647;
        1 + ((_mci_state >> 16) % 7) as i32
    }
}

#[allow(non_snake_case)]
impl Solution {
    pub fn mci_rand10_seq(n: i32, seed: i32) -> Vec<i32> {
        unsafe {
            _mci_state = ((seed as i64) % 2147483646) + 1;
        }
        let mut out = Vec::with_capacity(n as usize);
        for _ in 0..n {
            out.push(Solution::rand10());
        }
        out
    }
}
'''

_RAND_BEFORE_CJ = '''var _mciState: Int64 = 0

func rand7(): Int64 {
    _mciState = (_mciState * 48271) % 2147483647
    return 1 + ((_mciState >> 16) % 7)
}

class Solution {
    func mciRand10Seq(n: Int64, seed: Int64): ArrayList<Int64> {
        _mciState = (seed % 2147483646) + 1
        let out = ArrayList<Int64>()
        for (_ in 0..n) {
            out.add(MciSubject().rand10())
        }
        return out
    }
}
'''

_RAND_BEFORE_TS = '''let _mciState: number = 0;
function rand7(): number {
    _mciState = (_mciState * 48271) % 2147483647;
    return 1 + (Math.floor(_mciState / 65536) % 7);
}
class Solution {
    mciRand10Seq(n: number, seed: number): number[] {
        _mciState = (seed % 2147483646) + 1;
        const out: number[] = [];
        for (let i = 0; i < n; i++) out.push(new MciSubject().rand10());
        return out;
    }
}
'''

_RAND_BEFORE_C = '''static long _mci_state = 0;

int rand7(void) {
    _mci_state = (_mci_state * 48271L) % 2147483647L;
    return 1 + (int)((_mci_state >> 16) % 7);
}

int* mci_rand10_seq(int n, int seed, int* returnSize) {
    _mci_state = (seed % 2147483646L) + 1;
    int* out = (int*)malloc(sizeof(int) * (n > 0 ? (size_t)n : 1));
    for (int i = 0; i < n; i++) out[i] = rand10();
    *returnSize = n;
    return out;
}
'''

_CUSTOM_PY = '''_MCI_CUSTOM = (lambda x, y: x + y, lambda x, y: x * y, lambda x, y: x + 2 * y,
               lambda x, y: 3 * x + y, lambda x, y: x * x + y, lambda x, y: x + y * y,
               lambda x, y: x * x + y * y, lambda x, y: x * y + x + y,
               lambda x, y: 2 * x + 3 * y + 7)


class MciCustomFunction:
    def __init__(self, k):
        self._k = k

    def f(self, x, y):
        return _MCI_CUSTOM[self._k - 1](x, y)


class Solution:
    def mciFindSolution(self, function_id, z):
        return MciSubject().findSolution(MciCustomFunction(function_id), z)
'''

_CUSTOM_JS = '''class CustomFunction {
    constructor(k) {
        this._k = k;
    }
    f(x, y) {
        switch (this._k) {
            case 1: return x + y;
            case 2: return x * y;
            case 3: return x + 2 * y;
            case 4: return 3 * x + y;
            case 5: return x * x + y;
            case 6: return x + y * y;
            case 7: return x * x + y * y;
            case 8: return x * y + x + y;
            default: return 2 * x + 3 * y + 7;
        }
    }
}

function mciFindSolution(function_id, z) {
    return findSolution(new CustomFunction(function_id), z);
}
'''

_CUSTOM_CPP = '''class CustomFunction {
    int _k;
public:
    CustomFunction(int k) : _k(k) {}
    int f(int x, int y) {
        switch (_k) {
            case 1: return x + y;
            case 2: return x * y;
            case 3: return x + 2 * y;
            case 4: return 3 * x + y;
            case 5: return x * x + y;
            case 6: return x + y * y;
            case 7: return x * x + y * y;
            case 8: return x * y + x + y;
            default: return 2 * x + 3 * y + 7;
        }
    }
};

class Solution {
public:
    vector<vector<int>> mciFindSolution(int function_id, int z) {
        CustomFunction cf(function_id);
        return MciSubject().findSolution(cf, z);
    }
};
'''

_CUSTOM_JAVA = '''class CustomFunction {
    private final int _k;
    CustomFunction(int k) { _k = k; }
    public int f(int x, int y) {
        switch (_k) {
            case 1: return x + y;
            case 2: return x * y;
            case 3: return x + 2 * y;
            case 4: return 3 * x + y;
            case 5: return x * x + y;
            case 6: return x + y * y;
            case 7: return x * x + y * y;
            case 8: return x * y + x + y;
            default: return 2 * x + 3 * y + 7;
        }
    }
}

class Solution {
    public int[][] mciFindSolution(int function_id, int z) {
        CustomFunction cf = new CustomFunction(function_id);
        java.util.List<java.util.List<Integer>> r = new MciSubject().findSolution(cf, z);
        int[][] out = new int[r.size()][];
        for (int i = 0; i < r.size(); i++) {
            out[i] = new int[]{r.get(i).get(0), r.get(i).get(1)};
        }
        return out;
    }
}
'''

_CUSTOM_CS = '''public class CustomFunction {
    private readonly int _k;
    public CustomFunction(int k) { _k = k; }
    public int f(int x, int y) {
        switch (_k) {
            case 1: return x + y;
            case 2: return x * y;
            case 3: return x + 2 * y;
            case 4: return 3 * x + y;
            case 5: return x * x + y;
            case 6: return x + y * y;
            case 7: return x * x + y * y;
            case 8: return x * y + x + y;
            default: return 2 * x + 3 * y + 7;
        }
    }
}

public class Solution {
    public int[][] MciFindSolution(int function_id, int z) {
        var cf = new CustomFunction(function_id);
        var r = new MciSubject().FindSolution(cf, z);
        var mciOut = new int[r.Count][];
        for (int i = 0; i < r.Count; i++) mciOut[i] = new int[] { r[i][0], r[i][1] };
        return mciOut;
    }
}
'''

_CUSTOM_GO = '''func mciCustomGo(k int) func(int, int) int {
    return func(x, y int) int {
        switch k {
        case 1:
            return x + y
        case 2:
            return x * y
        case 3:
            return x + 2*y
        case 4:
            return 3*x + y
        case 5:
            return x*x + y
        case 6:
            return x + y*y
        case 7:
            return x*x + y*y
        case 8:
            return x*y + x + y
        default:
            return 2*x + 3*y + 7
        }
    }
}

func mciFindSolution(function_id, z int) [][]int {
    return findSolution(mciCustomGo(function_id), z)
}
'''

_CUSTOM_RUST = '''#[allow(dead_code)]
pub struct CustomFunction {
    k: i32,
}
#[allow(dead_code)]
impl CustomFunction {
    pub fn new(k: i32) -> Self {
        CustomFunction { k }
    }
    pub fn f(&self, x: i32, y: i32) -> i32 {
        match self.k {
            1 => x + y,
            2 => x * y,
            3 => x + 2 * y,
            4 => 3 * x + y,
            5 => x * x + y,
            6 => x + y * y,
            7 => x * x + y * y,
            8 => x * y + x + y,
            _ => 2 * x + 3 * y + 7,
        }
    }
}

#[allow(non_snake_case)]
impl Solution {
    pub fn mci_find_solution(function_id: i32, z: i32) -> Vec<Vec<i32>> {
        let cf = CustomFunction::new(function_id);
        Solution::find_solution(&cf, z)
    }
}
'''

_CUSTOM_CJ = '''class CustomFunction {
    private let k: Int64
    public init(k: Int64) {
        this.k = k
    }
    public func f(x: Int64, y: Int64): Int64 {
        match (k) {
            case 1 => x + y
            case 2 => x * y
            case 3 => x + 2 * y
            case 4 => 3 * x + y
            case 5 => x * x + y
            case 6 => x + y * y
            case 7 => x * x + y * y
            case 8 => x * y + x + y
            case _ => 2 * x + 3 * y + 7
        }
    }
}

class Solution {
    func mciFindSolution(function_id: Int64, z: Int64): ArrayList<ArrayList<Int64>> {
        return MciSubject().findSolution(CustomFunction(function_id), z)
    }
}
'''

_CUSTOM_TS = '''class CustomFunction {
    private k: number;
    constructor(k: number) {
        this.k = k;
    }
    f(x: number, y: number): number {
        switch (this.k) {
            case 1: return x + y;
            case 2: return x * y;
            case 3: return x + 2 * y;
            case 4: return 3 * x + y;
            case 5: return x * x + y;
            case 6: return x + y * y;
            case 7: return x * x + y * y;
            case 8: return x * y + x + y;
            default: return 2 * x + 3 * y + 7;
        }
    }
}
class Solution {
    mciFindSolution(function_id: number, z: number): number[][] {
        return new MciSubject().findSolution(new CustomFunction(function_id), z);
    }
}
'''

_CUSTOM_C = '''static int mci_custom_k = 0;

static int mci_custom_fn(int x, int y) {
    switch (mci_custom_k) {
        case 1: return x + y;
        case 2: return x * y;
        case 3: return x + 2 * y;
        case 4: return 3 * x + y;
        case 5: return x * x + y;
        case 6: return x + y * y;
        case 7: return x * x + y * y;
        case 8: return x * y + x + y;
        default: return 2 * x + 3 * y + 7;
    }
}

int** mci_find_solution(int function_id, int z, int* returnSize, int** returnColumnSizes) {
    mci_custom_k = function_id;
    return findSolution(mci_custom_fn, z, returnSize, returnColumnSizes);
}
'''

_TINY_PY = '''class Solution:
    def mciTiny(self, url):
        c = Codec()
        s1 = c.encode(url)
        c.encode(url + '#mci1')
        c.encode(url + '#mci2')
        return c.decode(s1)
'''

_TINY_JS = '''function mciTiny(url) {
    const s1 = encode(url);
    encode(url + '#mci1');
    encode(url + '#mci2');
    return decode(s1);
}
'''

_TINY_CPP = '''class Solution {
public:
    std::string mciTiny(std::string url) {
        MciSubject c;
        std::string s1 = c.encode(url);
        c.encode(url + "#mci1");
        c.encode(url + "#mci2");
        return c.decode(s1);
    }
};
'''

_TINY_JAVA = '''class Solution {
    public String mciTiny(String url) {
        Codec c = new Codec();
        String s1 = c.encode(url);
        c.encode(url + "#mci1");
        c.encode(url + "#mci2");
        return c.decode(s1);
    }
}
'''

_TINY_CS = '''public class Solution {
    public string MciTiny(string url) {
        var c = new Codec();
        string s1 = c.encode(url);
        c.encode(url + "#mci1");
        c.encode(url + "#mci2");
        return c.decode(s1);
    }
}
'''

_TINY_GO = '''func mciTiny(url string) string {
    c := Constructor()
    s1 := c.encode(url)
    c.encode(url + "#mci1")
    c.encode(url + "#mci2")
    return c.decode(s1)
}
'''

_TINY_RUST = '''#[allow(non_snake_case)]
impl Solution {
    pub fn mci_tiny(url: String) -> String {
        let mut c = Codec::new();
        let s1 = c.encode(url.clone());
        c.encode(url.clone() + "#mci1");
        c.encode(url.clone() + "#mci2");
        c.decode(s1)
    }
}
'''

_TINY_CJ = '''class Solution {
    func mciTiny(url: String): String {
        let c = Codec()
        let s1 = c.encode(url)
        c.encode(url + "#mci1")
        c.encode(url + "#mci2")
        return c.decode(s1)
    }
}
'''

_TINY_TS = '''class Solution {
    mciTiny(url: string): string {
        const c = new Codec();
        const s1 = c.encode(url);
        c.encode(url + '#mci1');
        c.encode(url + '#mci2');
        return c.decode(s1);
    }
}
'''

_TINY_C = '''char* mci_tiny(char* url) {
    char* s1 = encode(url);
    char* d1 = (char*)malloc(strlen(url) + 8);
    sprintf(d1, "%s#mci1", url);
    char* e1 = encode(d1);
    (void)e1;
    char* d2 = (char*)malloc(strlen(url) + 8);
    sprintf(d2, "%s#mci2", url);
    char* e2 = encode(d2);
    (void)e2;
    return decode(s1);
}
'''

_MOUNT_PY = '''class MountainArray:
    def __init__(self, data):
        self._data = list(data)
        self._calls = 0

    def get(self, index):
        if not 0 <= index < len(self._data):
            raise ValueError('API bound')
        self._calls += 1
        if self._calls > 100:
            raise ValueError('API call limit')
        return self._data[index]

    def length(self):
        return len(self._data)


class Solution:
    def mciFindInMountain(self, target, mountainArr):
        ma = MountainArray(mountainArr)
        return MciSubject().findInMountainArray(target, ma)
'''

_MOUNT_JS = '''function MountainArray(data) {
    this._d = data.slice();
    this._calls = 0;
    this.get = function (index) {
        if (index < 0 || index >= this._d.length) throw new Error('API bound');
        this._calls++;
        if (this._calls > 100) throw new Error('API call limit');
        return this._d[index];
    };
    this.length = function () { return this._d.length; };
}

function mciFindInMountain(target, mountainArr) {
    const ma = new MountainArray(mountainArr);
    return findInMountainArray(target, ma);
}
'''

_MOUNT_CPP = '''class MountainArray {
    std::vector<int> _d;
    int _calls = 0;
public:
    MountainArray(const std::vector<int>& d) : _d(d) {}
    int get(int index) {
        if (index < 0 || index >= (int)_d.size()) throw std::runtime_error("API bound");
        if (++_calls > 100) throw std::runtime_error("API call limit");
        return _d[index];
    }
    int length() { return (int)_d.size(); }
};

class Solution {
public:
    int mciFindInMountain(int target, std::vector<int> mountainArr) {
        MountainArray ma(mountainArr);
        return MciSubject().findInMountainArray(target, ma);
    }
};
'''

_MOUNT_JAVA = '''interface MountainArray {
    public int get(int index);
    public int length();
}

class MciMountainArr implements MountainArray {
    private final int[] _d;
    private int _calls = 0;
    MciMountainArr(int[] d) { _d = d; }
    public int get(int index) {
        if (index < 0 || index >= _d.length) throw new RuntimeException("API bound");
        if (++_calls > 100) throw new RuntimeException("API call limit");
        return _d[index];
    }
    public int length() { return _d.length; }
}

class Solution {
    public int mciFindInMountain(int target, int[] mountainArr) {
        MountainArray ma = new MciMountainArr(mountainArr);
        return new MciSubject().findInMountainArray(target, ma);
    }
}
'''

_MOUNT_CS = '''public interface MountainArray {
    int get(int index);
    int length();
}

internal class MciMountainArr : MountainArray {
    private readonly int[] _d;
    private int _calls = 0;
    public MciMountainArr(int[] d) { _d = d; }
    public int get(int index) {
        if (index < 0 || index >= _d.Length) throw new System.Exception("API bound");
        if (++_calls > 100) throw new System.Exception("API call limit");
        return _d[index];
    }
    public int length() { return _d.Length; }
}

public class Solution {
    public int MciFindInMountain(int target, int[] mountainArr) {
        MountainArray ma = new MciMountainArr(mountainArr);
        return new MciSubject().FindInMountainArray(target, ma);
    }
}
'''

_MOUNT_GO = '''type MountainArray struct {
    d []int
    calls int
}

func (m *MountainArray) get(index int) int {
    if index < 0 || index >= len(m.d) {
        panic("API bound")
    }
    m.calls++
    if m.calls > 100 {
        panic("API call limit")
    }
    return m.d[index]
}

func (m *MountainArray) length() int { return len(m.d) }

func mciFindInMountain(target int, mountainArr []int) int {
    ma := &MountainArray{d: mountainArr}
    return findInMountainArray(target, ma)
}
'''

_MOUNT_RUST = '''#[allow(dead_code)]
pub struct MountainArray {
    d: Vec<i32>,
    calls: i32,
}
#[allow(dead_code)]
impl MountainArray {
    pub fn new(d: Vec<i32>) -> Self {
        MountainArray { d, calls: 0 }
    }
    pub fn get(&self, index: i32) -> i32 {
        if index < 0 || index as usize >= self.d.len() {
            panic!("API bound");
        }
        assert!(self.calls < 100, "API call limit");
        let _ = self.calls;
        unsafe {
            let me = self as *const MountainArray as *mut MountainArray;
            (*me).calls += 1;
        }
        self.d[index as usize]
    }
    pub fn length(&self) -> i32 {
        self.d.len() as i32
    }
}

#[allow(non_snake_case)]
impl Solution {
    pub fn mci_find_in_mountain(target: i32, mountain_arr: Vec<i32>) -> i32 {
        let ma = MountainArray::new(mountain_arr);
        Solution::find_in_mountain_array(target, &ma)
    }
}
'''

_MOUNT_CJ = '''class MountainArray {
    private let d: ArrayList<Int64>
    private var calls: Int64
    public init(data: ArrayList<Int64>) {
        d = data
        calls = 0
    }
    public func get(index: Int64): Int64 {
        if (index < 0 || index >= d.size) {
            throw Exception("API bound")
        }
        calls += 1
        if (calls > 100) {
            throw Exception("API call limit")
        }
        return d[index]
    }
    public func length(): Int64 {
        return d.size
    }
}

class Solution {
    func mciFindInMountain(target: Int64, mountainArr: ArrayList<Int64>): Int64 {
        let ma = MountainArray(mountainArr)
        return MciSubject().findInMountainArray(target, ma)
    }
}
'''

_MOUNT_TS = '''class MountainArray {
    private d: number[];
    private calls: number;
    constructor(data: number[]) {
        this.d = data.slice();
        this.calls = 0;
    }
    get(index: number): number {
        if (index < 0 || index >= this.d.length) throw new Error('API bound');
        this.calls++;
        if (this.calls > 100) throw new Error('API call limit');
        return this.d[index];
    }
    length(): number {
        return this.d.length;
    }
}
class Solution {
    mciFindInMountain(target: number, mountainArr: number[]): number {
        const ma = new MountainArray(mountainArr);
        return new MciSubject().findInMountainArray(target, ma);
    }
}
'''

_MOUNT_C = '''
typedef struct MountainArray {
    const int* d;
    int n;
    int calls;
} MountainArray;

int get(struct MountainArray* m, int index) {
    if (!m || index < 0 || index >= m->n) abort();
    m->calls++;
    if (m->calls > 100) abort();
    return m->d[index];
}

int length(struct MountainArray* m) { return m->n; }

int mci_find_in_mountain(int target, int* mountainArr, int mountainArrSize) {
    struct MountainArray ma;
    ma.d = mountainArr;
    ma.n = mountainArrSize;
    ma.calls = 0;
    return findInMountainArray(target, &ma);
}
'''

# --------------------------------------------------------------------------
# Dispatch: assemble (entry, driver_code) per problem and language.
# --------------------------------------------------------------------------

def _entries(qid):
    """Driver-level entry dicts per language (language renderer conventions)."""
    if qid == 341:
        return {
            'python3': {'method_name': 'mciFlatten'},
            'javascript': {'method_name': 'mciFlatten'},
            'cpp': {'method_name': 'mciFlatten', 'param_types': ['string'],
                    'ret_type': 'vector<int>'},
            'java': {'method_name': 'mciFlatten', 'param_types': ['String'],
                     'ret_type': 'int[]'},
            'csharp': {'method_name': 'MciFlatten', 'param_types': ['string'],
                       'ret_type': 'int[]'},
            'golang': {'method_name': 'mciFlatten', 'param_types': ['string'],
                       'ret_type': '[]int'},
            'rust': {'method_name': 'mci_flatten',
                     'rust_params': [('s', 'String')], 'rust_ret': 'Vec<i32>'},
            'cangjie': {'method_name': 'mciFlatten', 'param_types': ['String'],
                        'ret_type': 'ArrayList<Int64>'},
            'arkts': {'method_name': 'mciFlatten', 'param_types': ['string'],
                      'ret_type': 'number[]'},
            'c': {'method_name': 'mci_flatten', 'c_ret': 'int*',
                  'c_params': [CParam('char*', 's'), CParam('int*', 'returnSize')]},
        }
    if qid == 385:
        return {
            'python3': {'method_name': 'mciNestedJson'},
            'javascript': {'method_name': 'mciNestedJson'},
            'cpp': {'method_name': 'mciNestedJson', 'param_types': ['string'],
                    'ret_type': 'string'},
            'java': {'method_name': 'mciNestedJson', 'param_types': ['String'],
                     'ret_type': 'String'},
            'csharp': {'method_name': 'MciNestedJson', 'param_types': ['string'],
                       'ret_type': 'string'},
            'golang': {'method_name': 'mciNestedJson', 'param_types': ['string'],
                       'ret_type': 'string'},
            'rust': {'method_name': 'mci_nested_json',
                     'rust_params': [('s', 'String')], 'rust_ret': 'String'},
            'cangjie': {'method_name': 'mciNestedJson', 'param_types': ['String'],
                        'ret_type': 'String'},
            'arkts': {'method_name': 'mciNestedJson', 'param_types': ['string'],
                      'ret_type': 'string'},
            'c': {'method_name': 'mci_nested_json', 'c_ret': 'char*',
                  'c_params': [CParam('char*', 's')]},
        }
    if qid == 449:
        return {
            'python3': {'method_name': 'mciCodec'},
            'javascript': {'method_name': 'mciCodec'},
            'cpp': {'method_name': 'mciCodec', 'param_types': ['string'],
                    'ret_type': 'string'},
            'java': {'method_name': 'mciCodec', 'param_types': ['String'],
                     'ret_type': 'String'},
            'csharp': {'method_name': 'MciCodec', 'param_types': ['string'],
                       'ret_type': 'string'},
            'golang': {'method_name': 'mciCodec', 'param_types': ['string'],
                       'ret_type': 'string'},
            'rust': {'method_name': 'mci_codec',
                     'rust_params': [('s', 'String')], 'rust_ret': 'String'},
            'cangjie': {'method_name': 'mciCodec', 'param_types': ['String'],
                        'ret_type': 'String'},
            'arkts': {'method_name': 'mciCodec', 'param_types': ['string'],
                      'ret_type': 'string'},
            'c': {'method_name': 'mci_codec', 'c_ret': 'char*',
                  'c_params': [CParam('char*', 's')]},
        }
    if qid == 470:
        return {
            'python3': {'method_name': 'mciRand10Seq'},
            'javascript': {'method_name': 'mciRand10Seq'},
            'cpp': {'method_name': 'mciRand10Seq', 'param_types': ['int', 'int'],
                    'ret_type': 'vector<int>'},
            'java': {'method_name': 'mciRand10Seq', 'param_types': ['int', 'int'],
                     'ret_type': 'int[]'},
            'csharp': {'method_name': 'MciRand10Seq', 'param_types': ['int', 'int'],
                       'ret_type': 'int[]'},
            'golang': {'method_name': 'mciRand10Seq', 'param_types': ['int', 'int'],
                       'ret_type': '[]int'},
            'rust': {'method_name': 'mci_rand10_seq',
                     'rust_params': [('n', 'i32'), ('seed', 'i32')],
                     'rust_ret': 'Vec<i32>'},
            'cangjie': {'method_name': 'mciRand10Seq', 'param_types': ['Int64', 'Int64'],
                        'ret_type': 'ArrayList<Int64>'},
            'arkts': {'method_name': 'mciRand10Seq', 'param_types': ['number', 'number'],
                      'ret_type': 'number[]'},
            'c': {'method_name': 'mci_rand10_seq', 'c_ret': 'int*',
                  'c_params': [CParam('int', 'n'), CParam('int', 'seed'),
                               CParam('int*', 'returnSize')]},
        }
    if qid == 1237:
        return {
            'python3': {'method_name': 'mciFindSolution'},
            'javascript': {'method_name': 'mciFindSolution'},
            'cpp': {'method_name': 'mciFindSolution', 'param_types': ['int', 'int'],
                    'ret_type': 'vector<vector<int>>'},
            'java': {'method_name': 'mciFindSolution', 'param_types': ['int', 'int'],
                     'ret_type': 'int[][]'},
            'csharp': {'method_name': 'MciFindSolution', 'param_types': ['int', 'int'],
                       'ret_type': 'int[][]'},
            'golang': {'method_name': 'mciFindSolution', 'param_types': ['int', 'int'],
                       'ret_type': '[][]int'},
            'rust': {'method_name': 'mci_find_solution',
                     'rust_params': [('function_id', 'i32'), ('z', 'i32')],
                     'rust_ret': 'Vec<Vec<i32>>'},
            'cangjie': {'method_name': 'mciFindSolution',
                        'param_types': ['Int64', 'Int64'],
                        'ret_type': 'ArrayList<ArrayList<Int64>>'},
            'arkts': {'method_name': 'mciFindSolution',
                      'param_types': ['number', 'number'], 'ret_type': 'number[][]'},
            'c': {'method_name': 'mci_find_solution', 'c_ret': 'int**',
                  'c_params': [CParam('int', 'function_id'), CParam('int', 'z'),
                               CParam('int*', 'returnSize'),
                               CParam('int**', 'returnColumnSizes')]},
        }
    if qid == 535:
        return {
            'python3': {'method_name': 'mciTiny'},
            'javascript': {'method_name': 'mciTiny'},
            'cpp': {'method_name': 'mciTiny', 'param_types': ['string'],
                    'ret_type': 'string'},
            'java': {'method_name': 'mciTiny', 'param_types': ['String'],
                     'ret_type': 'String'},
            'csharp': {'method_name': 'MciTiny', 'param_types': ['string'],
                       'ret_type': 'string'},
            'golang': {'method_name': 'mciTiny', 'param_types': ['string'],
                       'ret_type': 'string'},
            'rust': {'method_name': 'mci_tiny',
                     'rust_params': [('url', 'String')], 'rust_ret': 'String'},
            'cangjie': {'method_name': 'mciTiny', 'param_types': ['String'],
                        'ret_type': 'String'},
            'arkts': {'method_name': 'mciTiny', 'param_types': ['string'],
                      'ret_type': 'string'},
            'c': {'method_name': 'mci_tiny', 'c_ret': 'char*',
                  'c_params': [CParam('char*', 'url')]},
        }
    if qid == 1095:
        return {
            'python3': {'method_name': 'mciFindInMountain'},
            'javascript': {'method_name': 'mciFindInMountain'},
            'cpp': {'method_name': 'mciFindInMountain', 'param_types': ['int', 'vector<int>'],
                    'ret_type': 'int'},
            'java': {'method_name': 'mciFindInMountain', 'param_types': ['int', 'int[]'],
                     'ret_type': 'int'},
            'csharp': {'method_name': 'MciFindInMountain', 'param_types': ['int', 'int[]'],
                       'ret_type': 'int'},
            'golang': {'method_name': 'mciFindInMountain', 'param_types': ['int', '[]int'],
                       'ret_type': 'int'},
            'rust': {'method_name': 'mci_find_in_mountain',
                     'rust_params': [('target', 'i32'), ('mountainArr', 'Vec<i32>')],
                     'rust_ret': 'i32'},
            'cangjie': {'method_name': 'mciFindInMountain',
                        'param_types': ['Int64', 'ArrayList<Int64>'],
                        'ret_type': 'Int64'},
            'arkts': {'method_name': 'mciFindInMountain',
                      'param_types': ['number', 'number[]'], 'ret_type': 'number'},
            'c': {'method_name': 'mci_find_in_mountain', 'c_ret': 'int',
                  'c_params': [CParam('int', 'target'), CParam('int*', 'mountainArr'),
                               CParam('int', 'mountainArrSize')]},
        }
    raise ValueError(qid)


_NESTED_FULL_GO = _NESTED_BEFORE_GO + '''
func (n *NestedInteger) SetInteger(value int) {
    n.isInt = true
    n.val = value
}

func (n *NestedInteger) Add(elem NestedInteger) {
    n.isInt = false
    n.list = append(n.list, &elem)
}
'''


def _parts(lang, qid):
    """(before, after, entry) for the wrapped driver of one problem/language."""
    if qid in (23, 1171):
        return _linked(lang, qid)
    if qid == 284:
        before = _pick({
            'python3': _ITER_BEFORE_PY, 'javascript': _ITER_BEFORE_JS,
            'cpp': _ITER_BEFORE_CPP, 'java': _ITER_BEFORE_JAVA,
            'csharp': _ITER_BEFORE_CS, 'golang': _ITER_BEFORE_GO,
            'rust': '', 'cangjie': _ITER_BEFORE_CJ, 'arkts': _ITER_BEFORE_TS,
            'c': _ITER_BEFORE_C,
        }, lang)
        after = _pick({
            'python3': _PEEK_AFTER_PY, 'javascript': _PEEK_AFTER_JS,
            'cpp': _PEEK_AFTER_CPP, 'java': _PEEK_AFTER_JAVA,
            'csharp': _PEEK_AFTER_CS, 'golang': _PEEK_AFTER_GO,
            'rust': _PEEK_AFTER_RUST, 'cangjie': _PEEK_AFTER_CJ,
            'arkts': _PEEK_AFTER_TS, 'c': '',
        }, lang)
        return before, after, {}
    if qid == 341:
        before = _pick({
            'python3': _NESTED_BEFORE_PY, 'javascript': _NESTED_BEFORE_JS,
            'cpp': _NESTED_BEFORE_CPP, 'java': _NESTED_BEFORE_JAVA,
            'csharp': _NESTED_BEFORE_CS, 'golang': _NESTED_BEFORE_GO,
            'rust': _NESTED_BEFORE_RUST, 'cangjie': _NESTED_BEFORE_CJ,
            'arkts': _NESTED_BEFORE_TS, 'c': _NESTED_FULL_C,
        }, lang)
        after = _pick({
            'python3': _FLATTEN_AFTER_PY, 'javascript': _FLATTEN_AFTER_JS,
            'cpp': _FLATTEN_AFTER_CPP, 'java': _FLATTEN_AFTER_JAVA,
            'csharp': _FLATTEN_AFTER_CS, 'golang': _FLATTEN_AFTER_GO,
            'rust': _FLATTEN_AFTER_RUST, 'cangjie': _FLATTEN_AFTER_CJ,
            'arkts': _FLATTEN_AFTER_TS, 'c': _FLATTEN_AFTER_C,
        }, lang)
        return before, after, _entries(qid)[lang]
    if qid == 385:
        before = _pick({
            'python3': _NESTED_BEFORE_PY, 'javascript': _NESTED_BEFORE_JS,
            'cpp': _NESTED_BEFORE_CPP, 'java': _NESTED_BEFORE_JAVA,
            'csharp': _NESTED_CLASS_CS,
            'golang': _NESTED_FULL_GO,
            'rust': _NESTED_BEFORE_RUST, 'cangjie': _NESTED_BEFORE_CJ,
            'arkts': _NESTED_BEFORE_TS, 'c': _NESTED_FULL_C,
        }, lang)
        after = _pick({
            'python3': _DUMPS_PY, 'javascript': _DUMPS_JS,
            'cpp': _DUMPS_CPP, 'java': _DUMPS_JAVA,
            'csharp': _DUMPS_CS, 'golang': _DUMPS_GO,
            'rust': _DUMPS_RUST, 'cangjie': _DUMPS_CJ,
            'arkts': _DUMPS_TS, 'c': '',
        }, lang)
        return before, after, _entries(qid)[lang]
    if qid == 449:
        before = _pick({
            'python3': _TN_PY, 'javascript': _TN_JS, 'cpp': _TN_CPP,
            'java': _TN_JAVA, 'csharp': _TN_CS, 'golang': _TN_GO,
            'rust': _TN_RUST, 'cangjie': _TN_CJ, 'arkts': _TN_TS, 'c': _TN_C,
        }, lang)
        after = _pick({
            'python3': _CODEC_AFTER_PY, 'javascript': _CODEC_AFTER_JS,
            'cpp': _CODEC_AFTER_CPP, 'java': _CODEC_AFTER_JAVA,
            'csharp': _CODEC_AFTER_CS, 'golang': _CODEC_AFTER_GO,
            'rust': _CODEC_AFTER_RUST, 'cangjie': _CODEC_AFTER_CJ,
            'arkts': _CODEC_AFTER_TS, 'c': _CODEC_AFTER_C,
        }, lang)
        return before, after, _entries(qid)[lang]
    if qid == 470:
        return '', _pick({
            'python3': _RAND_BEFORE_PY, 'javascript': _RAND_BEFORE_JS,
            'cpp': _RAND_BEFORE_CPP, 'java': _RAND_BEFORE_JAVA,
            'csharp': _RAND_BEFORE_CS, 'golang': _RAND_BEFORE_GO,
            'rust': _RAND_BEFORE_RUST, 'cangjie': _RAND_BEFORE_CJ,
            'arkts': _RAND_BEFORE_TS, 'c': _RAND_BEFORE_C,
        }, lang), _entries(qid)[lang]
    if qid == 1237:
        return '', _pick({
            'python3': _CUSTOM_PY, 'javascript': _CUSTOM_JS,
            'cpp': _CUSTOM_CPP, 'java': _CUSTOM_JAVA,
            'csharp': _CUSTOM_CS, 'golang': _CUSTOM_GO,
            'rust': _CUSTOM_RUST, 'cangjie': _CUSTOM_CJ,
            'arkts': _CUSTOM_TS, 'c': _CUSTOM_C,
        }, lang), _entries(qid)[lang]
    if qid == 535:
        return '', _pick({
            'python3': _TINY_PY, 'javascript': _TINY_JS, 'cpp': _TINY_CPP,
            'java': _TINY_JAVA, 'csharp': _TINY_CS, 'golang': _TINY_GO,
            'rust': _TINY_RUST, 'cangjie': _TINY_CJ, 'arkts': _TINY_TS,
            'c': _TINY_C,
        }, lang), _entries(qid)[lang]
    if qid == 1095:
        return '', _pick({
            'python3': _MOUNT_PY, 'javascript': _MOUNT_JS, 'cpp': _MOUNT_CPP,
            'java': _MOUNT_JAVA, 'csharp': _MOUNT_CS, 'golang': _MOUNT_GO,
            'rust': _MOUNT_RUST, 'cangjie': _MOUNT_CJ, 'arkts': _MOUNT_TS,
            'c': _MOUNT_C,
        }, lang), _entries(qid)[lang]
    raise ValueError(qid)


def _pick(table, lang):
    if lang not in table:
        raise ValueError(f'special batch: no adapter for language {lang!r}')
    return table[lang]


def wrap(lang, qid, src):
    """(entry, driver_user_code) for one special qid in one language.

    The subject keeps its LeetCode-facing names and is renamed only where the
    wrapper needs the original name (class Solution / the design class name).
    """
    before, after, entry = _parts(lang, qid)
    # q1095 C/C++ need MountainArray type complete before the subject references it.
    if qid == 1095 and lang == 'cpp' and 'class MountainArray' in after:
        cut = after.index('class Solution {')
        before += after[:cut]
        after = after[cut:]
    if qid == 1095 and lang == 'c' and 'typedef struct MountainArray' in after:
        cut = after.index('int mci_find_in_mountain(')
        before += after[:cut]
        after = after[cut:]
    # q470 C/C++/C# need rand7/SolBase declared before subject uses it.
    if qid == 470 and lang == 'c' and 'int* mci_rand10_seq(' in after:
        cut = after.index('int* mci_rand10_seq(')
        before += after[:cut]
        after = after[cut:]
    if qid == 470 and lang == 'cpp' and 'class Solution {' in after:
        cut = after.index('class Solution {')
        before += after[:cut]
        after = after[cut:]
    if qid == 470 and lang == 'csharp' and 'public class Solution {' in after:
        cut = after.index('public class Solution {')
        before += after[:cut]
        after = after[cut:]
    # q1237 C++/C# need CustomFunction declared before subject uses it.
    if qid == 1237 and lang == 'cpp' and 'class CustomFunction' in after:
        cut = after.index('class Solution {')
        before += after[:cut]
        after = after[cut:]
    if qid == 1237 and lang == 'csharp' and 'public class CustomFunction' in after:
        cut = after.index('public class Solution {')
        before += after[:cut]
        after = after[cut:]
    renames = []
    needs_subject_rename = (qid in (23, 1171, 385, 470, 1237, 1095)
                           or (qid == 535 and lang == 'cpp'))
    if lang in ('python3', 'cpp', 'java', 'csharp', 'cangjie', 'arkts'):
        if needs_subject_rename:
            renames.append((r'\bSolution\b', 'MciSubject'))
        if qid == 284:
            renames.append((r'\bPeekingIterator\b', 'MciSubject'))
    elif lang == 'javascript':
        if qid == 284:
            renames.append((r'\bPeekingIterator\b', 'MciSubject'))
    elif lang == 'golang':
        if qid == 284:
            renames.append((r'\bPeekingIterator\b', 'mciSubject'))
            renames.append((r'\bConstructor\b', 'mciSubjectNew'))
    elif lang == 'rust':
        if qid == 284:
            renames.append((r'\bPeekingIterator\b', 'MciSubject'))
    for pattern, replacement in renames:
        src = re.sub(pattern, replacement, src)
    return entry, before + src + '\n' + after
