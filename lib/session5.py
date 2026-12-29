"""Single owner. Only cache pure JSON metadata pinned by caller, never auth, sessions or clients."""
from collections import OrderedDict
from pathlib import Path
import runpy,json
_e=runpy.run_path(str(Path(__file__).with_name('engine.py')))
Bundle,budget,compact,accept,dump,size,digest=(_e[k] for k in ('Bundle','budget','compact','accept','dump','size','digest'))
class Session:
    def __init__(self,sid,src):
        self.bundle=Bundle(sid,src);self.cache=OrderedDict();self.archive={};self.active=None
    def check(self):
        if self.bundle is None:raise RuntimeError('closed')
    def load(self,name,revision,init):
        self.check()
        if not name or not revision:raise ValueError('explicit revision required')
        key=name,revision
        if key not in self.cache:
            raw=dump(init())
            if size(raw)>262144:raise OverflowError('component too large')
            self.cache[key]=raw
            if len(self.cache)>16:self.cache.popitem(last=False)
        self.cache.move_to_end(key);return json.loads(self.cache[key])
    def prepare(self,root,rows,*,window,used,reserve,cap=8192,optional=()):
        self.check();self.active=None;self.file_stamp=None
        limit=budget(window,used,reserve,cap);doc=self.bundle.get(root,limit)
        rows=[tuple(r) for r in rows]
        if any(len(r)!=3 or not all(type(x)==str for x in r) for r in rows):raise ValueError('string triples')
        raw=dump(rows);key=digest(raw)
        if size(raw)>4194304:raise OverflowError('provide scoped records')
        service={'tool','history','memory','notice'}
        body,duplicates=compact(rows,size(raw));keep=[];choices=[];skipped=set(duplicates)
        for i,(role,name,_) in enumerate(rows):
            if i in skipped:continue
            if role in service and name and name in optional:choices.append(i)
            else:keep.append(i)
        def render(indices):return dump(dict(documents=json.loads(doc),history=[rows[i] for i in sorted(indices)]))
        text=render(keep);left=limit-size(text)
        if left<0:raise OverflowError('mandatory history too large')
        for i in reversed(choices):
            n=size(dump(rows[i]))+bool(keep)
            if n<=left:keep.append(i);left-=n
            else:skipped.add(i)
        text=render(keep)
        if size(text)>limit:raise OverflowError('budget')
        rev=digest(dump([self.bundle.session,root,key,text]));self.active=(rev,root,doc,limit,digest(text))
        self.archive={key:raw}
        return dict(text=text,source=key,revision=rev,omitted=sorted(skipped),bytes=size(text))
    def restore(self,key):
        self.check();return list(map(tuple,json.loads(self.archive[key])))
    def verify(self,packet,answer,expected):
        if not self.active:return False
        rev,root,doc,limit,checksum=self.active
        try:
            return (packet['source'] in self.archive and digest(packet['text'])==checksum and
                self.bundle.get(root,limit)==doc and accept(answer,expected,revision=packet['revision'],current=rev))
        except (KeyError,TypeError,ValueError,OverflowError):return False
    def _files(self,root,sources):
        from concurrent.futures import ThreadPoolExecutor
        index=tuple((k,tuple(deps)) for k,(_,deps) in sources.items())
        keys=self.bundle.route(root,index)
        def read_one(k):
            path=Path(sources[k][0])
            if not path.is_absolute() or not path.is_file() or path.is_symlink():raise ValueError('approved absolute regular file required')
            with path.open('rb') as f:data=f.read(1048577)
            if len(data)>1048576:raise OverflowError(k)
            return str(path),data.decode('utf8')
        if len(keys)>32:raise OverflowError('scope')
        with ThreadPoolExecutor(min(4,len(keys))) as pool:values=dict(zip(keys,pool.map(read_one,keys)))
        deps=dict(index)
        return {k:(v,deps[k]) for k,(_,v) in values.items()},digest(dump([(k,values[k],deps[k]) for k in keys]))
    def read(self,root,sources,rows,**kwargs):
        self.check();self.active=None
        self.bundle.src,stamp=self._files(root,sources)
        packet=self.prepare(root,rows,**kwargs);self.file_stamp=stamp
        return packet
    def verify_files(self,packet,answer,expected,sources):
        if not self.active or self.file_stamp is None:return False
        try:
            _,stamp=self._files(self.active[1],sources)
            return stamp==self.file_stamp and self.verify(packet,answer,expected)
        except (OSError,ValueError,OverflowError,KeyError):return False
    def close(self):
        self.cache.clear();self.archive.clear();self.active=None;self.bundle=None
