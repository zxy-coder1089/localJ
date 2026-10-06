# -*- coding: utf-8 -*-
r"""「任意合法答案」的答案校验器。

问题
----
有些题目面明确允许返回**任意一个合法答案**，而判题器一直在做**精确比较**——
于是模型返回一个完全合法的、只是与语料里那条不同的答案时会被判 WA。
实测 q1304：语料期望 `n=3 -> [1,-1,0]`，模型返回 `[-1,1,0]`（和为零、3 个互异整数，
题面原文 "return **any** array"），却被判错。

为什么不能用「归一化后比较」
----------------------------
这些题的合法答案集合没有统一的规范形（q922 要求奇偶位置各就各位，
排序就被破坏了）。所以只能用**谓词**：拿到返回值 + 该用例的输入，判断它是否合法。

为什么放在驱动里
----------------
差分校验 (`differential.verify_with_lang`) 也通过 `render_plain_driver` 跑参考解，
所以只要驱动改用校验器，判题与语料校验**两边同时生效**，不会出现口径不一致。

已覆盖
------
- q1304 `sumZero(n)`：返回任意 n 个互异整数，和为 0。
"""
from __future__ import annotations

# qid -> 校验器名
ANSWER_VALIDATORS: dict[int, str] = {
    1304: "sum_zero",
}

# 每个校验器的参数名（与题面签名一致），用于生成调用
VALIDATOR_PARAMS: dict[str, list[str]] = {
    "sum_zero": ["n"],
}


def has_validator(qid: int) -> bool:
    return qid in ANSWER_VALIDATORS


def call(lang_key: str, qid: int, got_expr: str, arg_names: list[str]) -> str:
    """生成调用校验器的表达式。"""
    name = ANSWER_VALIDATORS[qid]
    args = ", ".join([got_expr] + arg_names)
    if lang_key == "rust":
        return f"_valid(&{got_expr}, {', '.join(arg_names)})"
    if lang_key == "c":
        # C 的返回值带长度，另行处理（见 render._render_c_driver）。
        return f"_valid({args})"
    if lang_key == "csharp":
        # 必须待在类型里：顶层裸方法会撞 CS8803。
        return f"_Valid.check({args})"
    return f"_valid({args})"


# --------------------------------------------------------------------------
# 各语言的校验器实现。参数顺序：返回值, 然后是用例输入。
# --------------------------------------------------------------------------
_HELPERS: dict[str, dict[str, str]] = {
    "sum_zero": {
        "python3": """
def _valid(got, n):
    if not isinstance(got, list) or len(got) != n:
        return False
    if len(set(got)) != n:
        return False
    return sum(got) == 0
""",
        "javascript": """
function _valid(got, n) {
    if (!Array.isArray(got) || got.length !== n) return false;
    if (new Set(got).size !== n) return false;
    let s = 0; for (const x of got) s += x;
    return s === 0;
}
""",
        "cpp": """
static bool _valid(const std::vector<int>& got, long long n) {
    if ((long long)got.size() != n) return false;
    std::set<int> _s(got.begin(), got.end());
    if ((long long)_s.size() != n) return false;
    long long _sum = 0;
    for (size_t _i = 0; _i < got.size(); ++_i) _sum += got[_i];
    return _sum == 0;
}
""",
        "c": """
static int _valid(int *got, int gotLen, long long n) {
    if ((long long)gotLen != n) return 0;
    long long _sum = 0;
    for (int _i = 0; _i < gotLen; ++_i) {
        _sum += got[_i];
        for (int _j = _i + 1; _j < gotLen; ++_j)
            if (got[_i] == got[_j]) return 0;
    }
    return _sum == 0;
}
""",
        "java": """
static boolean _valid(int[] got, long n) {
    if (got == null || (long) got.length != n) return false;
    java.util.Set<Integer> _s = new java.util.HashSet<Integer>();
    long _sum = 0;
    for (int x : got) { _s.add(x); _sum += x; }
    if ((long) _s.size() != n) return false;
    return _sum == 0;
}
""",
        "csharp": """
static class _Valid {
    public static bool check(int[] got, long n) {
        if (got == null || (long) got.Length != n) return false;
        var _s = new System.Collections.Generic.HashSet<int>();
        long _sum = 0;
        foreach (int x in got) { _s.Add(x); _sum += x; }
        if ((long) _s.Count != n) return false;
        return _sum == 0;
    }
}
""",
        "golang": """
func _valid(got []int, n int) bool {
    if len(got) != n { return false }
    seen := make(map[int]bool)
    sum := 0
    for _, x := range got {
        if seen[x] { return false }
        seen[x] = true
        sum += x
    }
    return sum == 0
}
""",
        "rust": """
fn _valid<T: Into<i64>>(got: &Vec<i32>, n: T) -> bool {
    let n: i64 = n.into();
    if got.len() as i64 != n { return false; }
    let mut s = std::collections::HashSet::new();
    let mut sum: i64 = 0;
    for &x in got.iter() {
        if !s.insert(x) { return false; }
        sum += x as i64;
    }
    sum == 0
}
""",
    },
}


def helper(lang_key: str, qid: int) -> str:
    """该校验器在该语言下的函数源码（无校验器时返回空串）。"""
    name = ANSWER_VALIDATORS.get(qid)
    if not name:
        return ""
    d = _HELPERS.get(name, {})
    src = d.get(lang_key, "")
    return (src + "\n") if src else ""
