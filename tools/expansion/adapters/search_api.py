"""Bind the two ordered-query APIs in isolated per-test wrappers."""
from dataclasses import replace
import re
from local.harness.typespec import Param,Int
from local.harness.render import CParam

def wrap(lang,q,sig,entry,src):
    bad=q==278
    key='bad' if bad else 'pick'
    api='isBadVersion' if bad else 'guess'
    m=entry['method_name']
    sig=replace(sig,params=(*sig.params,Param(key,Int())))
    name='mciProbe'
    out=dict(entry,method_name=name)
    if 'param_types' in entry:out['param_types']=entry['param_types']*2
    expr='x>=mciCut' if bad else '(x<mciCut?1:(x>mciCut?-1:0))'
    typ='bool' if bad else 'int'
    init='mciCut=k; mciCalls=0; mciBound=n;'
    check='++mciCalls; if(x<1 || x>mciBound)'
    before=after=''
    if lang=='python3':
        before=f"""def {api}(x):
    global _calls
    _calls+=1
    if not 1<=x<=_limit:raise ValueError('API query')
    return {'x>=_cut' if bad else '(_cut>x)-(_cut<x)'}
"""
        after=f"""_subject=Solution
class Solution:
    def {name}(self,n,k):
        global _calls,_limit,_cut
        _calls,_limit,_cut=0,n,k
        return _subject().{m}(n)
"""
    elif lang in ('javascript','arkts'):
        ts=lang=='arkts'
        t=':number' if ts else ''
        before=f'let mciCut=0,mciCalls=0,mciBound=0; function {api}(x{t}){{{check}throw new Error("API query");return {expr};}}'
        if ts:
            src=re.sub(r'\bSolution\b','MciSubject',src)
            after=f'class Solution {{ {name}(n:number,k:number):number{{{init}return new MciSubject().{m}(n);}} }}'
        else:
            call=f'{m}(isBadVersion)(n)' if bad else f'{m}(n)'
            after=f'function {name}(n,k){{{init}return {call};}}'
    elif lang in ('cpp','c'):
        before=f'int mciCut,mciCalls,mciBound; {typ} {api}(int x){{{check}abort();return {expr};}}'
        if lang=='cpp':
            src=re.sub(r'\bSolution\b','MciSubject',src)
            after=f'class Solution {{ public: int {name}(int n,int k){{{init}return MciSubject().{m}(n);}} }};'
        else:
            out['c_params']=[*entry['c_params'],CParam('int',key)]
            after=f'int {name}(int n,int k){{{init}return {m}(n);}}'
    elif lang in ('java','csharp'):
        java=lang=='java'
        if not java and bad:api='IsBadVersion'
        if java and bad:typ='boolean'
        parent='VersionControl' if bad else 'GuessGame'
        err='IllegalArgumentException' if java else 'System.ArgumentException'
        src=re.sub(r'\bSolution\b','MciSubject',src)
        src=src.replace('public class MciSubject','class MciSubject')
        after=f'''class {parent} {{
    protected static int mciCut,mciBound,mciCalls;
    protected {typ} {api}(int x){{{check}throw new {err}();return {expr};}}
}}
class Solution {'extends' if java else ':'} {parent} {{
    public int {name}(int n,int k){{{init}return new MciSubject().{m}(n);}}
}}'''
    elif lang=='golang':
        body='return x>=mciCut' if bad else 'if x<mciCut {return 1}; if x>mciCut {return -1}; return 0'
        after=f'''var mciCut,mciBound,mciCalls int
func {api}(x int) {typ} {{mciCalls++; if x<1 || x>mciBound {{panic("API query")}}; {body}}}
func {name}(n,k int) int {{{init}return {m}(n)}}'''
    elif lang=='rust':
        out['rust_params']=[('n','i32'),('k','i32')]
        body='x>=mciCut' if bad else 'if x<mciCut {1} else if x>mciCut {-1} else {0}'
        fn=f'fn {api}({"&self," if bad else ""}x:i32)->{"bool" if bad else "i32"}{{unsafe{{mciCalls+=1;assert!(x>=1 && x<=mciBound);{body}}}}}'
        call=f'Solution.{m}(n)' if bad else f'Solution::{m}(n)'
        after=f'''static mut mciCut:i32=0;
static mut mciBound:i32=0;
static mut mciCalls:i32=0;
{'' if bad else fn}
impl Solution {{
    {fn if bad else ''}
    pub fn {name}(n:i32,k:i32)->i32{{unsafe{{{init}{call}}}}}
}}'''
    elif lang=='cangjie':
        body='return x >= mciCut' if bad else 'if (x < mciCut) { return 1 }\n if (x > mciCut) { return -1 }\n return 0'
        src=re.sub(r'\bSolution\b','MciSubject',src)
        after=f'''var mciCut: Int64 = 0
var mciBound: Int64 = 0
var mciCalls: Int64 = 0
func {api}(x: Int64): {"Bool" if bad else "Int64"} {{
    mciCalls += 1
    if (x < 1 || x > mciBound) {{ throw Exception("API query") }}
    {body}
}}
class Solution {{
    func {name}(n: Int64,k: Int64): Int64 {{
        mciCut = k
        mciBound = n
        mciCalls = 0
        return MciSubject().{m}(n)
    }}
}}'''
    else:raise ValueError(lang)
    return sig,out,before+'\n'+src+'\n'+after+'\n'
