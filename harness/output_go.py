"""Go input-only driver, preserving explicitly declared import aliases."""
import json

from local.harness.typespec import PlainSig, UnsupportedProblemError


def render_go_output(sig, entry, inputs, user_code):
    from local.harness.render import (harvest_go_imports, clean_go_user_code,
                                      _GO_USER_PKG_MARKERS, _arg_expr, value_expr)
    from local.harness import dataio
    specs = harvest_go_imports(user_code)
    code = clean_go_user_code(user_code)
    if not specs:
        specs = [spec for spec, marker in _GO_USER_PKG_MARKERS if marker in code]
        # LeetCode snippets omit imports, including packages used by the driver.
        # Preserve the conventional user names instead of aliasing these away.
        for path in ('fmt', 'os', 'reflect', 'encoding/json'):
            name = path.rsplit('/', 1)[-1]
            if name + '.' in code and f'"{path}"' not in specs:
                specs.append(f'"{path}"')
    # The driver uses the same alias as an existing user import. Blank imports
    # can safely become named; dot imports need unqualified function names.
    def require(path, fallback):
        for i, spec in enumerate(specs):
            if spec.split('"')[1] == path:
                alias = spec.split('"')[0].strip() or path.rsplit('/', 1)[-1]
                if alias == '_':
                    specs[i] = fallback + ' "' + path + '"'
                    alias = fallback
                return '' if alias == '.' else alias + '.'
        specs.append(f'{fallback} "{path}"')
        return fallback + '.'
    fmt = require('fmt', '_mci_fmt')
    js = require('encoding/json', '_mci_json')
    reflect = require('reflect', '_mci_reflect')
    # Huge [][]int arguments become one compact token string parsed at run time.
    # A 200k-row composite literal makes the Go compiler exceed its memory budget
    # (q3480: compile killed in a 3 GB container). Only shapes declared as
    # [][]int are compacted; everything else keeps the historical literal path.
    param_types = entry.get("param_types") or []
    big: dict[tuple[int, int], str] = {}
    if isinstance(sig, PlainSig):
        for i, case in enumerate(inputs):
            for j, p in enumerate(sig.params):
                if j < len(param_types) and param_types[j] == "[][]int":
                    payload = dataio.large_integer_matrix(case["args"][p.name])
                    if payload is not None:
                        big[(i, j)] = payload
    rows_helper = ""
    if big:
        strings_alias = require('strings', '_mci_strings')
        strconv_alias = require('strconv', '_mci_strconv')
        rows_helper = (
            'func _mciRows(d string, rows int) [][]int {\n'
            f'fs := {strings_alias}Fields(d)\n'
            'p := 0\n'
            'out := make([][]int, rows)\n'
            'for i := 0; i < rows; i++ {\n'
            f'n, _ := {strconv_alias}Atoi(fs[p]); p++\n'
            'row := make([]int, n)\n'
            'for j := 0; j < n; j++ {\n'
            f'row[j], _ = {strconv_alias}Atoi(fs[p]); p++\n'
            '}\n'
            'out[i] = row\n'
            '}\n'
            'return out\n'
            '}\n')
    parts = ['package main\nimport (\n', '\n'.join(specs), '\n)\n', code, '\n',
             'func _mci_normalize(value interface{}) interface{} {\n',
             'if value == nil { return nil }\n',
             f'v := {reflect}ValueOf(value)\n',
             f'if v.Kind() == {reflect}Slice || v.Kind() == {reflect}Array {{\n',
             'out := make([]interface{}, v.Len())\n',
             'for i := range out { out[i] = _mci_normalize(v.Index(i).Interface()) }\n',
             'return out\n}\nreturn value\n}\n',
             'func _mci_emit(c int, op int, value interface{}) {\n',
             f'data, err := {js}Marshal(map[string]interface{{}}{{"case":c,"op":op,"value":_mci_normalize(value)}})\n',
             'if err != nil { panic(err) }\n',
             f'{fmt}Println("MCIBENCH_OUTPUT_V1 " + string(data))\n',
             '}\n', rows_helper, 'func main() {\n']
    if isinstance(sig, PlainSig):
        if sig.ret is None:
            raise UnsupportedProblemError('void plain output requires a mutation contract')
        for i, case in enumerate(inputs):
            pre: list[str] = []
            arg_exprs: list[str] = []
            for j, p in enumerate(sig.params):
                payload = big.get((i, j))
                if payload is not None:
                    text = payload
                    chunks = [text[k:k + 48000] for k in range(0, len(text), 48000)]
                    lit = strings_alias + 'Join([]string{' + ', '.join(json.dumps(c) for c in chunks) + '}, "")'
                    name = f'_mci_a{j}'
                    pre.append(f'{name} := _mciRows({lit}, {len(case["args"][p.name])})\n')
                    arg_exprs.append(name)
                else:
                    arg_exprs.append(_arg_expr('golang', entry, sig, j, case['args'][p.name]))
            args = ', '.join(arg_exprs)
            if pre:
                parts.append('{\n' + ''.join(pre)
                             + f'got := {entry["method_name"]}({args}); _mci_emit({i}, 0, got)\n}}\n')
            else:
                parts.append(f'{{ got := {entry["method_name"]}({args}); _mci_emit({i}, 0, got) }}\n')
    else:
        methods = {name: (params, ret) for name, params, ret in sig.methods}
        for i, case in enumerate(inputs):
            if not case['ops'] or case['ops'][0] != sig.class_name or len(case['ops']) != len(case['args']):
                raise ValueError('invalid design operation plan')
            parts.append('{\n')
            for j, (op, values) in enumerate(zip(case['ops'], case['args'])):
                params, ret = methods['__init__' if op == sig.class_name else op]
                if len(params) != len(values):
                    raise ValueError('design argument count mismatch')
                args = ', '.join(value_expr('golang', v, p.typ) for p, v in zip(params, values))
                if op == sig.class_name:
                    parts.append(f'obj := Constructor({args})\n_ = obj\n')
                    value = 'nil'
                else:
                    call = f'obj.{op[0].upper() + op[1:]}({args})'
                    if ret is None:
                        parts.append(call + '\n')
                        value = 'nil'
                    else:
                        value = call
                parts.append(f'_mci_emit({i}, {j}, {value})\n')
            parts.append('}\n')
    parts.append('}\n')
    return ''.join(parts)
