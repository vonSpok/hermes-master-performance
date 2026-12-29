"""Local bounded measurements; no network, persistence or raw content in metrics."""
import runpy
from pathlib import Path
from time import perf_counter_ns
batch=runpy.run_path(str(Path(__file__).with_name('hmp_safe.py')))['batch']

def measure(tasks, accept, *, grouped=True, key='text', expected_type=str):
    tasks=list(tasks)
    if not tasks or not callable(accept):
        raise ValueError('nonempty reads and acceptance function required')
    seen=set()
    for name,fn in tasks:
        if not isinstance(name,str) or not name.strip() or name in seen or not callable(fn):
            raise ValueError('invalid or duplicate read')
        seen.add(name)
    zero=perf_counter_ns()
    def now(): return perf_counter_ns()-zero
    spans=[]
    def timed(fn):
        def read():
            span={'start':now()};spans.append(span)
            try: return fn()
            finally: span['end']=now()
        return read
    work=[(name,timed(fn)) for name,fn in tasks]
    rows=[]
    for group in ([work] if grouped else [[item] for item in work]):
        rows.extend(batch(group,key,expected_type))
    last=now()
    for row,span in zip(rows,spans,strict=True):
        span['accepted']=row['ok'] and accept(row) is True
        span['checked']=now()
    return rows,{'unit':'ns','ready':0,'start':spans[0]['start'],'last':last,'qa':now(),
                 'items':spans,'grouped':grouped,'read_ns':sum(s['end']-s['start'] for s in spans)}
