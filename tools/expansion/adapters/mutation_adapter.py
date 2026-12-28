"""Input-only mutation wrappers. Results are post-call data, never expected values."""
from dataclasses import replace
from collections import Counter
import re
from local.harness.typespec import ListT,Int
from local.harness.render import CParam

MUTATIONS={27,31,75,88,189,283,324,344,443,1089}
def valid_mutation(qid,got,args,expected):
    if not isinstance(got,list) or any(type(x) is not int for x in got):return False
    if qid in (27,443):
        if not got or got[0]!=expected['length'] or len(got)!=got[0]+1:return False
        if qid==27:return Counter(got[1:])==Counter(expected['unordered_prefix'])
        return got[1:]==[ord(x) for x in expected['prefix']]
    if qid==344:return got==[ord(x) for x in expected]
    if qid==324:
        return Counter(got)==Counter(args['nums']) and all((a<b if i%2==0 else a>b) for i,(a,b) in enumerate(zip(got,got[1:])))
    if qid not in MUTATIONS:raise ValueError(qid)
    return got==expected

def wrap(lang,q,sig,entry,source):
    assert q in MUTATIONS
    prefix=q in (27,443)
    chars=q in (344,443)
    name='mciObserveMutation'
    method=entry['method_name']
    params=[f'v{i}' for i in range(len(sig.params))]
    args=', '.join(params)
    types=entry.get('param_types',[])
    decl=', '.join(t+' '+v for t,v in zip(types,params))
    out=dict(entry,method_name=name)
    new_sig=replace(sig,ret=ListT(Int()))
    suffix=''
    if lang=='python3':
        stmt=('k = ' if prefix else '')+f'MciSubject().{method}({args})'
        expr='[ord(c) for c in data]' if chars else 'data'
        body=(f'if type(k) is not int or k < 0 or k > len(v0): return [-1]\n        data = v0[:k]\n        return [k] + {expr}' if prefix else f'data = v0\n        return {expr}')
        suffix=f'''MciSubject = Solution
class Solution:
    def {name}(self, {args}):
        {stmt}
        {body}
'''
    elif lang in ('arkts','javascript'):
        if lang=='arkts':
            decl=', '.join(v+': '+t for t,v in zip(types,params))
            call=f'new MciSubject().{method}({args})'
            source=re.sub(r'\bSolution\b','MciSubject',source)
            head=f'class Solution {{ {name}({decl}): number[] {{'
            tail='}}'
            out['ret_type']='number[]'
        else:
            call=f'{method}({args})'
            head=f'function {name}({args}) {{'
            tail='}'
        stmt=('const k=' if prefix else '')+call+';'
        expr='data.map((c: string)=>c.length===1?c.charCodeAt(0):-1)' if chars else 'data'
        if lang=='javascript':expr=expr.replace('c: string','c')
        body=(f'if(!Number.isInteger(k)||k<0||k>v0.length) return [-1]; const data=v0.slice(0,k); return [k].concat({expr});' if prefix else f'const data=v0; return {expr};')
        suffix=head+stmt+body+tail
    elif lang in ('java','csharp','cpp'):
        source=re.sub(r'\bSolution\b','MciSubject',source)
        if lang=='cpp':
            decl=', '.join(t+('& ' if t.startswith('vector') else ' ')+v for t,v in zip(types,params))
            head=f'class Solution {{ public: vector<int> {name}({decl}) {{'
            call=f'MciSubject().{method}({args})'
            size='(int)v0.size()'
            alloc='vector<int> ans(count+offset);'
            tail='}};'
            out['ret_type']='vector<int>'
        else:
            java=lang=='java'
            head=f'class Solution {{ public int[] {name}({decl}) {{'
            call=f'new MciSubject().{method}({args})'
            size='v0.length' if java else 'v0.Length'
            alloc='int[] ans = new int[count+offset];'
            tail='}}'
            out['ret_type']='int[]'
        stmt=(f'int count={call}; if(count<0 || count>{size}) count=-1;' if prefix else f'{call}; int count={size};')
        suffix=head+stmt+f'int offset={int(prefix)}; '+alloc.replace('count+offset','(count<0?1:count+offset)')+('ans[0]=count;' if prefix else '')+'for(int i=0;i<count;i++) ans[i+offset]=(int)v0[i]; return ans;'+tail
    elif lang=='c':
        ps=entry['c_params']
        assert ps[0].is_ptr and ps[1].ctype=='int'
        decl=', '.join(f'{p.ctype} x{i}' for i,p in enumerate(ps))
        call=method+'('+', '.join('x'+str(i) for i in range(len(ps)))+')'
        stmt=(f'int count={call}; if(count<0 || count>x1) count=-1;' if prefix else f'{call}; int count=x1;')
        suffix=f'''int* {name}({decl}, int *outSize) {{
            {stmt}
            *outSize=count<0?1:count+{int(prefix)};
            int *ans=malloc(sizeof(int)*(*outSize ? *outSize : 1));
            if(!ans) abort();
            {'ans[0]=count;' if prefix else ''}
            for (int i=0;i<count;i++) ans[i+{int(prefix)}]=(int)x0[i];
            return ans;
        }}'''
        out.update(c_ret='int*',c_params=[*ps,CParam('int*','returnSize')])
    elif lang=='golang':
        decl=', '.join(v+' '+t for t,v in zip(types,params))
        call=f'{method}({args})'
        stmt=(f'k:={call}; if k<0 || k>len(v0) {{return []int{{-1}}}}' if prefix else call+'; k:=len(v0)')
        suffix=f'''func {name}({decl}) []int {{
            {stmt}
            result:=make([]int,k+{int(prefix)})
            {'result[0]=k' if prefix else ''}
            for i:=0;i<k;i++ {{ result[i+{int(prefix)}]=int(v0[i]) }}
            return result
        }}'''
        out['ret_type']='[]int'
    elif lang=='rust':
        types=[t.replace('&mut ','') for _,t in entry['rust_params']]
        out.update(rust_params=list(zip(params,types)),rust_ret='Vec<i32>')
        decl=', '.join(('mut ' if t.startswith('Vec') else '')+v+': '+t for v,t in zip(params,types))
        args=', '.join(('&mut ' if t.startswith('Vec') else '')+v for v,t in zip(params,types))
        call=f'Self::{method}({args})'
        stmt=(f'let k={call}; if k<0 || k as usize>v0.len() {{return vec![-1];}} let mut ans=vec![k];' if prefix else call+'; let k=v0.len(); let mut ans=Vec::new();')
        suffix=f'''impl Solution {{ pub fn {name}({decl})->Vec<i32> {{
            {stmt}
            for i in 0..k as usize {{ ans.push(v0[i] as i32); }}
            ans
        }} }}'''
    elif lang=='cangjie':
        source=re.sub(r'\bSolution\b','MciSubject',source)
        decl=', '.join(v+': '+t for t,v in zip(types,params))
        call=f'MciSubject().{method}({args})'
        stmt=(f'let k = {call}\n        if (k < 0 || k > v0.size) {{ return Array<Int64>(1, repeat: -1) }}' if prefix else call+'\n        let k = v0.size')
        value='Int64(UInt32(v0[i]))' if chars else 'v0[i]'
        suffix=f'''class Solution {{
    func {name}({decl}): Array<Int64> {{
        {stmt}
        let out = Array<Int64>(k+{int(prefix)}, repeat: k)
        for (i in 0..k) {{ out[i+{int(prefix)}] = {value} }}
        return out
    }}
}}'''
        out['ret_type']='Array<Int64>'
    else:raise ValueError(lang)
    return new_sig,out,source+'\n'+suffix+'\n'
