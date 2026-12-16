"""The same deterministic input contract for generation and translation.

Never use the verdict to choose a wrapper. Preserve the original separately.
"""
from __future__ import annotations

import ast
import re
import textwrap
from functools import lru_cache

from local.common import LABEL_TO_KEY, load_snippet
from local.gen_testcases.design_cases import DESIGN_QIDS

CONTRACT = (
    "Return the complete submission matching the supplied interface. Include the "
    "function signature and its implementation, and the enclosing class or impl "
    "block when shown. Preserve the names and types. Do not return a bare body. "
    "Output code only, without main(), tests, Markdown or explanations."
)


def generation_prompt(prompt: str) -> str:
    """Update old JSONL instructions without touching the problem or its examples."""
    start = prompt.rfind("- Strictly follow the interface")
    end = prompt.rfind("Function/Class Interface:")
    if 0 <= start < end:
        prompt = prompt[:start] + "- " + CONTRACT + "\n" + prompt[end:]
    return prompt.replace(
        "- You must only implement the function body/class methods according to the given interface.",
        "- Implement the given interface in full.", 1)


@lru_cache(maxsize=32768)
def template(qid, key):
    return load_snippet(qid, key)


def _python(code, snippet):
    declarations = re.findall(r"(?m)^\s*def\s+(\w+)\s*\(", snippet)
    if len(declarations) != 1 or not snippet.strip().endswith(":"):
        return code, "unsupported"
    name = declarations[0]
    if re.search(r"(?m)^\s*class\s+Solution\b", code):
        return code, "complete"
    method = re.search(r"(?m)^def\s+" + re.escape(name) + r"\s*\(", code)
    if method:
        if not re.search(r"\(\s*self\b", method.string[method.start():].split("\n")[0]):
            return code, "ambiguous"
        prefix, block = code[:method.start()] + "class Solution:", code[method.start():]
        indent = "    "
    else:
        prefix, block, indent = snippet.rstrip(), code, "        "
    # Old clean_code stripped the leading indentation of the first line only.
    # Keep the original relative indentation if valid. Never repair logic.
    first, _, rest = block.partition("\n")
    widths = [len(x) - len(x.lstrip(" ")) for x in rest.splitlines() if x.strip()]
    variants = [block]
    if widths and min(widths) and not first.rstrip().endswith(":"):
        variants.insert(0, first + "\n" + textwrap.dedent(rest))
    for body in variants:
        wrapped = prefix + "\n" + textwrap.indent(body, indent) + "\n"
        try:
            ast.parse(wrapped)
        except (ValueError, SyntaxError):
            continue
        return wrapped, "method" if method else "body"
    return code, "ambiguous"


def adapt(qid: int, language: str, raw: str) -> tuple[str, str]:
    """Fill a single template hole. Unknown and multi-method templates fail closed."""
    key = LABEL_TO_KEY.get(language, language)
    if qid in DESIGN_QIDS or not raw.strip():
        return raw, "unsupported"
    try:
        snippet = template(qid, key)
    except (OSError, ValueError, KeyError):
        return raw, "unsupported"
    if not isinstance(snippet, str):
        return raw, "unsupported"
    code = textwrap.dedent(raw).strip()
    if key == "python3":
        wrapped, kind = _python(code, snippet)
        return (raw, kind) if wrapped == code else (wrapped, kind)
    holes = list(re.finditer(r"\{\s*\}", snippet))
    if len(holes) != 1:
        return raw, "unsupported"
    hole = holes[0]
    head = snippet[:hole.start()]
    names = re.findall(r"\b(\w+)\s*\(", re.sub(r"/\*.*?\*/", "", head, flags=re.S))
    if key == "javascript":
        names = re.findall(r"\b(?:var|const|let)\s+(\w+)\s*=", head)
    if not names:
        return raw, "unsupported"
    name = re.escape(names[-1])
    has_class = re.search(r"\b(?:class|struct|impl)\s+Solution\b", head)
    if re.search(r"\b(?:class|struct|impl)\s+Solution\b", code):
        return raw, "complete"
    if key == "javascript" and re.search(r"\b" + name + r"\s*=|\bfunction\s+" + name + r"\s*\(", code):
        return raw, "complete"
    signature = re.search(r"(?m)^[ \t]*(?:[\w<>:,*&\[\]?.]+[ \t]+)*" + name +
                          r"\s*\([^;{}]*\)[^;{}]*\{", code)
    if signature:
        if not has_class:
            return raw, "complete"
        if signature.start() and code[:signature.start()].strip().startswith(("#", "import ", "using ", "use ")):
            return raw, "ambiguous"
        outer = head[:head.index("{") + 1]
        if key == "cpp" and not re.search(r"\bpublic\s*:", code):
            outer += "\npublic:"
        return outer + "\n" + code + "\n}" + (";" if key == "cpp" else "") + "\n", "method"
    if re.match(r"(?:#include|package\b|import\b|using namespace\b|use\s|class\s|impl\s|func\s+\w+|(?:pub )?fn\s+\w+)", code):
        return raw, "ambiguous"
    # A braced answer may continue with sibling helpers. Insert that block in
    # place of the empty one so those helpers stay outside the entry method.
    if code.startswith("{") and code.endswith("}") and code.count("{") == code.count("}"):
        return head + code + "\n" + snippet[hole.end():] + "\n", "body"
    return head + "{\n" + code + "\n}" + snippet[hole.end():] + "\n", "body"
