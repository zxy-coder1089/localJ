"""C# input-only driver with standard JSON return serialization."""
from local.harness.typespec import PlainSig, UnsupportedProblemError


def render_csharp_output(sig, entry, inputs, user_code):
    from local.harness.render import PRELUDE, clean_cs_user_code, _arg_expr, _cs_val
    from local.harness import dataio
    usings, code = clean_cs_user_code(user_code)
    # The encoded reader is selected by the DECLARED C# parameter type: Python
    # int may be a C# long (q2302 k) and IList<int> cannot take an int[] from
    # rd.il() (q2860 casts it to List<int>).  Unsupported declared types keep
    # the historical literal driver.
    cs_reader = {'int': 'i', 'long': 'l', 'bool': 'b', 'double': 'f',
                 'string': 's', 'int[]': 'il', 'string[]': 'sl', 'int[][]': 'ml'}
    cs_types = entry.get('param_types') or []
    enc_text = ''
    if (isinstance(sig, PlainSig) and inputs
            and len(cs_types) == len(sig.params)
            and all(t in cs_reader for t in cs_types)):
        try:
            tokens = []
            for c in inputs:
                for p in sig.params:
                    dataio._enc_value(c['args'][p.name], p.typ, tokens)
            enc_text = ' '.join(tokens)
        except Exception:
            enc_text = ''
    use_enc = bool(enc_text) and len(enc_text) > 1_000_000
    parts = [PRELUDE['csharp'], '\n'.join(usings), '\n', code, r'''
public class Judge {
    static void Emit(int c, int op, object value) {
        Console.WriteLine("MCIBENCH_OUTPUT_V1 " + System.Text.Json.JsonSerializer.Serialize(
            new { @case = c, op = op, value = value }));
    }
    public static void Main(string[] args) {
''']
    if use_enc:
        # A multi-megabyte Main full of array literals costs seconds of C# JIT
        # per chunk (q3169/3355/3362/3480/3495).  A single compact token string
        # plus the token reader keeps the method tiny.
        parts.insert(4, dataio.PRELUDE_BY_LANG['csharp'] + '\n')
    if isinstance(sig, PlainSig):
        if sig.ret is None:
            raise UnsupportedProblemError('void plain output requires a mutation contract')
        if use_enc:
            parts.append('var rd = new _Rd(' + dataio.literal('csharp', enc_text) + ');\n')
            for i, case in enumerate(inputs):
                stmts = ''.join(f'var _a{j} = rd.{cs_reader[cs_types[j]]}();\n'
                                for j in range(len(sig.params)))
                args = ', '.join(f'_a{j}' for j in range(len(sig.params)))
                parts.append('{ var sol = new Solution();\n' + stmts
                             + f'var got = sol.{entry["method_name"]}({args}); Emit({i}, 0, got); }}\n')
        else:
            for i, case in enumerate(inputs):
                args = ', '.join(_arg_expr('csharp', entry, sig, j, case['args'][p.name])
                                 for j, p in enumerate(sig.params))
                parts.append(f'{{ var sol = new Solution(); var got = sol.{entry["method_name"]}({args}); Emit({i}, 0, got); }}\n')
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
                args = ', '.join(_cs_val(v, p.typ) for p, v in zip(params, values))
                if op == sig.class_name:
                    parts.append(f'var obj = new {sig.class_name}({args});\n')
                    value = 'null'
                else:
                    method = op[0].upper() + op[1:]
                    call = f'obj.{method}({args})'
                    if ret is None:
                        parts.append(call + ';\n')
                        value = 'null'
                    else:
                        value = call
                parts.append(f'Emit({i}, {j}, {value});\n')
            parts.append('}\n')
    parts.append('}\n}\n')
    return ''.join(parts)
