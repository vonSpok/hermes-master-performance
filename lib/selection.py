"""Resolve one explicit section plus dependencies in an authorized index."""
import re,runpy
from pathlib import Path
from graphlib import TopologicalSorter
prepare=runpy.run_path(str(Path(__file__).with_name('focus.py')))['prepare']

def select(sources,topic,deps,*,limit=8192,revision=None):
    tokens=set(re.findall(r'[\w./\\-]+',topic.casefold()))
    hits=[name for name in sources if name.casefold() in tokens]
    if len(hits)!=1:raise ValueError('need one explicit section')
    pending=hits.copy();graph={}
    while pending:
        key=pending.pop()
        if key in graph:continue
        children=deps.get(key,[])
        if key not in sources or type(children)!=list or not all(type(c)==str for c in children):
            raise ValueError('invalid dependency')
        graph[key]=children;pending.extend(children)
    return prepare(sources,list(TopologicalSorter(graph).static_order()),limit=limit,revision=revision)
