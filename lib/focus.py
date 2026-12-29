"""Only explicitly authorized, independent, read-only callbacks. One request; no persistent cache."""
import hashlib,json,re
from concurrent.futures import ThreadPoolExecutor

def prepare(sources,required,topic='',limit=8192,revision=None):
    if not isinstance(required,list) or not required or type(limit)!=int or limit<1 or not isinstance(topic,str):
        raise ValueError('invalid selection')
    if any(type(k)!=str or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,64}',k) or not callable(v) for k,v in sources.items()):
        raise ValueError('invalid allowlist')
    if len(set(required))!=len(required) or not set(required)<=sources.keys():
        raise ValueError('missing/duplicate input')
    tokens=set(re.findall(r'[a-zA-Z0-9_.-]+',topic.lower()))
    optional=[k for k in sources if k not in required and k.lower() in tokens][:3]
    keys=required+optional
    def read(k):
        v=sources[k]()
        if type(v)!=str or not v.strip():raise ValueError('invalid input: '+k)
        return v
    with ThreadPoolExecutor(max_workers=min(4,len(keys))) as pool:
        data=dict(zip(keys,pool.map(read,keys)))
    def encode():return json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()
    while len(encode())>limit and optional:del data[optional.pop()]
    payload=encode()
    if len(payload)>limit:raise ValueError('required context exceeds byte budget')
    digest=hashlib.sha256(payload).hexdigest()
    if revision is not None and revision!=digest:raise ValueError('revision changed')
    return dict(docs=data,revision=digest,bytes=len(payload),omitted=[k for k in sources if k not in data])
