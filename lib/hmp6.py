"""Single-owner catalog for trusted, immutable, explicitly authorized flat directories."""
import json,re,os,stat
from pathlib import Path

class Catalog:
    def __init__(self,root):
        self.root=Path(root)
        if not self.root.is_absolute() or self.root.resolve()!=self.root: raise ValueError('root')
        self.cache={}; self.hits=0

    def read(self,entry='index',cap=8192):
        if type(cap)!=int or not 0<cap<=65536: raise ValueError('budget')
        result={}; active=set(); fresh={}; left=cap
        def visit(key):
            nonlocal left
            if key in active: raise ValueError('cycle')
            if key in result: return
            if len(result)>=64 or not re.fullmatch('[a-z][a-z0-9_-]{0,63}',key) or getattr(os.path,"isreserved",lambda k:False)(key): raise ValueError('key')
            path=self.root/key
            try:
                s=path.lstat()
                if not stat.S_ISREG(s.st_mode) or getattr(s,'st_file_attributes',0)&1024 or s.st_nlink!=1 or path.resolve()!=path: raise ValueError('link')
                with path.open('rb') as f: raw=f.read(left+1)
            except OSError as e: raise ValueError('missing') from e
            left-=len(raw)
            if left<0 or not raw: raise ValueError('size')
            if key in self.cache and raw==self.cache[key][0]:
                _,text,deps=self.cache[key]; self.hits+=1
            else:
                text=raw.decode('utf8').strip()
                if not text or '\0' in text: raise ValueError('empty')
                if text.startswith('Use '): deps=text[4:].split(' and ')
                elif key==entry or text.startswith('Use'): raise ValueError('manifest')
                else: deps=[]
            if key==entry and not deps: raise ValueError('manifest')
            active.add(key); result[key]=text; fresh[key]=(raw,text,deps)
            for d in deps: visit(d)
            active.remove(key)
        visit(entry)
        if len(json.dumps(result,ensure_ascii=False).encode())>cap: raise ValueError('envelope')
        self.cache=fresh
        return result

    def close(self): self.cache.clear()
