"""HMP5: operate only on caller-authorized immutable data, never raw chat history."""
import hashlib,json
from functools import lru_cache

def dump(x):return json.dumps(x,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def size(s):return len(s.encode('utf8'))
def digest(s):return hashlib.sha256(s.encode('utf8')).hexdigest()
def budget(window,used,reserve,cap):
    # All in the same units, e.g. conservative UTF-8 bytes.
    if any(type(n)!=int or n<0 for n in (window,used,reserve,cap)):raise ValueError('units')
    n=min(cap,window-used-reserve)
    if n<=0:raise OverflowError('no headroom')
    return n

def compile_route(root,index):
    deps=dict(index);seen=set();active=set();keys=[]
    def visit(k):
        if k in active:raise ValueError('cycle')
        if k in seen:return
        active.add(k);keys.append(k)
        for child in deps[k]:visit(child)
        active.remove(k);seen.add(k)
    visit(root);return tuple(keys)

class Bundle:
    def __init__(self,session,src):
        if not session:raise ValueError('session')
        self.session=session;self.src=src;self.hits=0
        self.route=lru_cache(32)(compile_route);self.last=None
    def get(self,root,limit):
        snap={k:(v,tuple(d)) for k,(v,d) in self.src.items()}
        if any(type(k)!=str or type(v)!=str or any(type(x)!=str for x in d) for k,(v,d) in snap.items()):raise TypeError('index')
        keys=self.route(root,tuple((k,d) for k,(_,d) in snap.items()))
        items=tuple((k,snap[k][0]) for k in keys)
        if self.last and self.last[0]==items:
            text=self.last[1];self.hits+=1
        else:text=dump(dict(items))
        if size(text)>limit:raise OverflowError('mandatory data exceeds budget')
        self.last=(items,text);return text

def compact(rows,limit):
    # Only adjacent identical service records with a stable identity. Keep originals outside.
    out=[];removed=[]
    for i,row in enumerate(rows):
        role,key,text=row
        if role in ('notice','tool','memory','history') and key and out and row==out[-1]:removed.append(i)
        else:out.append(row)
    data=dump(out)
    if size(data)>limit:raise OverflowError('retain source; narrow requested scope')
    return data,removed

def accept(raw,expected,*,revision=None,current=None):
    def unique(pairs):
        if len(dict(pairs))!=len(pairs):raise ValueError('duplicate')
        return dict(pairs)
    def bad(_):raise ValueError('nonfinite')
    if revision!=current or not isinstance(raw,str):return False
    try:
        actual=json.loads(raw,object_pairs_hook=unique,parse_constant=bad)
        def canonical(x):return json.dumps(x,allow_nan=False,sort_keys=True)
        return canonical(actual)==canonical(expected)
    except (ValueError,TypeError,RecursionError):return False
