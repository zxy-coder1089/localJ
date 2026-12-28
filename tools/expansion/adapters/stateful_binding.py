"""v4 prototype: bind stateful operations to the specific task's C/Rust interface.
Keep arguments alive until the whole scenario ends. Never use expected values.
"""
import re,math
from local.common import load_snippet
from local.harness.typespec import DesignSig
from local.harness.render import PRELUDE,_esc
from local.harness.output_c import SERIALIZER as C_HEADER,_emit
from local.harness.output_rust import SERIALIZER as RUST_HEADER

def require(ok,detail):
    if not ok: raise ValueError(detail)

def plans(sig,cases):
    methods={name:len(params) for name,params,_ in sig.methods}
    for i,case in enumerate(cases):
        ops,args=case["ops"],case["args"]
        require(ops and len(ops)==len(args),"unpaired design actions")
        for j,(op,vals) in enumerate(zip(ops,args)):
            require((op==sig.class_name)==(j==0),"constructor position")
            require(j==0 or op!="__init__","unexpected constructor")
            key=op if j else "__init__"
            require(key in methods and len(vals)==methods[key],f"invalid {op} arguments")
            yield i,j,op,vals,len(ops)

def scalar(t,v):
    if t=="double":
        require(type(v) in (int,float) and math.isfinite(v),"invalid double")
        return repr(float(v))
    if t=="char":
        require(isinstance(v,str) and len(v)==1 and v.isascii(),"non-ASCII char")
        return str(ord(v))
    size={"int":32,"long long":64}[t]
    require(type(v) is int and -2**(size-1)<=v<2**(size-1),"out-of-range integer")
    return str(v)+("LL" if size==64 else "")

def c_inputs(decls,values,prefix):
    out=[]
    args=[]
    pos=0
    def array(name,typ,items):
        out.append(f"{typ} {name}[] = {{{','.join(items) or '0'}}};")
    def text(name,value):
        require(type(value) is str and "\x00" not in value,"invalid string")
        out.append(f'char {name}[] = "{_esc(value)}";')
    for idx,val in enumerate(values):
        t,_=decls[pos]
        pos+=1
        var=f"{prefix}_a{idx}"
        if t in ("int","long long","double","char"):
            args.append(scalar(t,val))
            continue
        args.append(var)
        if t=="char*" and isinstance(val,str):
            text(var,val)
            continue
        require(isinstance(val,list) and decls[pos][0]=="int","array size missing")
        pos+=1
        args.append(str(len(val)))
        if t in ("int*","long long*","char*"):
            array(var,t[:-1],[scalar(t[:-1],v) for v in val])
        elif t in ("char**","int**"):
            names=[]
            for k,row in enumerate(val):
                name=f"{var}_r{k}"
                names.append(name)
                if t=="char**":text(name,row)
                else:array(name,"int",[scalar("int",x) for x in row])
            array(var,t[:-1],names)
            if t=="int**":
                require(decls[pos][0]=="int*","column sizes missing")
                pos+=1
                array(var+"_cols","int",[str(len(row)) for row in val])
                args.append(var+"_cols")
        else:raise ValueError(t)
    return out,args,[typ for typ,_ in decls[pos:]]

def render_c(q,sig,cases,code):
    c=load_snippet(q,"c")
    c=re.sub(r"/\*.*?\*/|//[^\n]*","",c,flags=re.S)
    table={}
    for ret,name,params in re.findall(r"(?m)^\s*([\w*]+)\s+(\w+)\s*\(([^)]*)\)\s*\{",c):
        table[name]=(ret,[p.strip().rsplit(None,1) for p in params.split(",") if p.strip()])
    cls=sig.class_name
    stem=cls[:1].lower()+cls[1:]
    parts=[PRELUDE["c"],C_HEADER,code,"int main(void) {"]
    for i,j,op,vals,total in plans(sig,cases):
        if j==0:parts.append("{")
        func=stem+("Create" if not j else op[0].upper()+op[1:])
        ret,params=table[func]
        if j==0:require(ret==cls+"*","bad constructor result")
        else:require(params[0][0]==cls+"*","bad receiver")
        decls,args,extra=c_inputs(params[1:] if j else params,vals,f"_mc{j}")
        parts.extend(decls)
        if j:args.insert(0,"obj")
        if j:parts.append("{")
        size=cols=None
        if ret in ("int*","int**","char**","double*"):
            require(extra==(["int*","int**"] if ret=="int**" else ["int*"]),"result shape")
            size="_n"
            parts.append("int _n = 0;")
            args.append("&_n")
            if ret=="int**":
                cols="_cols"
                parts.append("int *_cols = NULL;")
                args.append("&_cols")
        else:require(not extra,"unused C parameters")
        call=f"{func}({', '.join(args)});"
        if j==0:parts.append(f"{ret} obj = "+call)
        else:parts.append(call if ret=="void" else f"{ret} _got = "+call)
        parts.append(_emit(i,j,ret if j else "void",size=size,columns=cols))
        if j:parts.append("}")
        if j+1==total:
            if stem+"Free" in table:parts.append(f"{stem}Free(obj);")
            parts.append("}")
    return "\n".join(parts+["return 0;","}"])

def rust_value(typ,val):
    if typ.startswith("Vec<") and typ.endswith(">"):
        return "vec!["+",".join(rust_value(typ[4:-1],x) for x in val)+"]"
    if typ=="String":return '"'+_esc(val,rust=True)+'".to_string()'
    if typ=="char":
        require(len(val)==1,"single char required")
        return "'"+_esc(val,single=True,rust=True)+"'"
    return scalar({"i32":"int","i64":"long long","f64":"double"}[typ],val).removesuffix("LL")+typ

def render_rust(q,sig,cases,code):
    norm=lambda name:name.replace("_","").lower()
    methods={}
    for name,args in re.findall(r"\bfn\s+(\w+)\s*\(([^)]*)\)",load_snippet(q,"rust")):
        types=[x.split(":",1)[1].strip() for x in args.split(",") if ":" in x]
        require(norm(name) not in methods,"ambiguous method")
        methods[norm(name)]=name,types
    parts=[RUST_HEADER,code,"fn main() {"]
    for i,j,op,vals,total in plans(sig,cases):
        name,types=methods[norm(op) if j else "new"]
        args=", ".join(rust_value(t,v) for t,v in zip(types,vals,strict=True))
        if j==0:
            parts.append(f"{{ let mut obj = {sig.class_name}::new({args});")
            value="()"
        else:value=f"obj.{name}({args})"
        parts.append(f"mci_emit({i}, {j}, &({value}));")
        if j+1==total:parts.append("}")
    return "\n".join(parts+["}"])
