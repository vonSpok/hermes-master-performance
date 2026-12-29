from pathlib import Path
import runpy
base=Path(__file__).resolve().parent
Catalog=runpy.run_path(str(base/'hmp6.py'))['Catalog']
Session=runpy.run_path(str(base/'session5.py'))['Session']

class Work(Session):
    def __init__(self,task,root):
        super().__init__(task,{})
        self.catalog=Catalog(root)
        self.snapshot=None

    def build(self,rows,*,window,used,reserve,cap=8192,optional=()):
        self.active=None
        self.check()
        docs=self.catalog.read(cap=cap)
        self.bundle.src={k:(text,list(self.catalog.cache[k][2])) for k,text in docs.items()}
        packet=self.prepare('index',rows,window=window,used=used,reserve=reserve,cap=cap,optional=optional)
        self.snapshot=self.catalog.cache.copy()
        self.cap=cap
        return packet

    def accept(self,packet,answer,expected):
        if not self.active:return False
        try:self.catalog.read(cap=self.cap)
        except (ValueError,OSError):return False
        return self.snapshot==self.catalog.cache and self.verify(packet,answer,expected)

    def close(self):
        self.snapshot=None
        self.catalog.close()
        super().close()
