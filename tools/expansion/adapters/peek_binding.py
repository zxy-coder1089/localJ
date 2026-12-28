OPS={
    'PeekingIterator':('mci_peeking_create','cctor','struct PeekingIterator*',['int*','int']),
    'peek':('mci_peek_fwd','method','int',[]),
    'next':('mci_next_fwd','method','int',[]),
    'hasNext':('mci_hasnext_fwd','method','bool',[]),
}
def bind():
    from local.harness import render,output_cangjie
    render.DESIGN_OPS[284]={'c':{'ops':OPS}}
    orig=output_cangjie._design_decl_types
    def types(q):
        ctor,methods=orig(q)
        return (['Array<Int64>'] if q==284 else ctor),methods
    output_cangjie._design_decl_types=types
    render_original=output_cangjie._render_design
    def design(sig,inputs,qid,encoders,parts):
        if qid!=284:return render_original(sig,inputs,qid,encoders,parts)
        for i,c in enumerate(inputs):
            parts.append(cj_case(i,c))
    output_cangjie._render_design=design

def cj_case(i,c):
    nums=','.join(str(int(v)) for v in c['args'][0][0])
    ops=','.join(str(['peek','next','hasNext'].index(v)) for v in c['ops'][1:])
    return f'    mciTrace({i}, _mciInts("{nums}"), _mciInts("{ops}"))\n'
