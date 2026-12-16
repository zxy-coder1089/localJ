"""ArkTS input-only driver.

ArkTS is Huawei's static TypeScript dialect, so the wire format is plain
JSON.stringify and the value literals are the JavaScript ones. What makes this
file ArkTS rather than JavaScript is what happens *before* execution: the driver
is compiled by the official `ohos-typescript` frontend (the compiler DevEco's
ets-loader drives), so type errors in the submission are Compile Error, exactly
like on a real ArkTS project.
"""
from __future__ import annotations

from local.harness.typespec import DesignSig, PlainSig, UnsupportedProblemError


def render_arkts_output(sig, entry, inputs, user_code, qid=None) -> str:
    from local.harness.render import _js_val

    parts = [
        "function _mciEmit(c: number, op: number, value: Object | null): void {\n",
        '    console.log("MCIBENCH_OUTPUT_V1 " + JSON.stringify({ case: c, op: op, value: value }));\n',
        "}\n",
        user_code.rstrip() + "\n",
    ]
    if isinstance(sig, DesignSig):
        methods = {name: (params, ret) for name, params, ret in sig.methods}
        for i, case in enumerate(inputs):
            var = f"_obj_{i}"
            parts.append("{\n")
            for j, (opname, values) in enumerate(zip(case["ops"], case["args"])):
                if opname == sig.class_name:
                    args = ", ".join(_js_val(v, p.typ) for p, v in zip(methods["__init__"][0], values))
                    parts.append(f"    const {var}: {sig.class_name} = new {sig.class_name}({args});\n")
                    parts.append(f"    _mciEmit({i}, {j}, null);\n")
                    continue
                params, ret = methods[opname]
                args = ", ".join(_js_val(v, p.typ) for p, v in zip(params, values))
                if ret is None:
                    parts.append(f"    {var}.{opname}({args});\n")
                    parts.append(f"    _mciEmit({i}, {j}, null);\n")
                else:
                    parts.append(f"    _mciEmit({i}, {j}, {var}.{opname}({args}));\n")
            parts.append("}\n")
        return "".join(parts)

    if not isinstance(sig, PlainSig):
        raise UnsupportedProblemError("ArkTS output driver needs a plain signature")
    if sig.ret is None:
        raise UnsupportedProblemError("void plain output requires a mutation contract")

    for i, case in enumerate(inputs):
        args = ", ".join(_js_val(case["args"][p.name], p.typ) for p in sig.params)
        parts.append(
            "{\n"
            "    const _sol: Solution = new Solution();\n"
            f"    _mciEmit({i}, 0, _sol.{entry['method_name']}({args}));\n"
            "}\n")
    return "".join(parts)
