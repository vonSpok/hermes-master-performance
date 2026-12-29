"""Shape only. No repair of a strict external contract. Validate semantics downstream."""
import json,math

def brief(kind):
    if kind not in (list,dict):raise ValueError('unsupported shape')
    return 'Raw JSON '+('array' if kind is list else 'object')+' only; no wrapper.'

def decode(text,kind,*,envelope=None):
    brief(kind)
    def unique(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):raise ValueError('duplicate key')
        return obj
    def finite(s):
        n=float(s)
        if not math.isfinite(n):raise ValueError('not finite')
        return n
    data=json.loads(text,object_pairs_hook=unique,parse_constant=finite,parse_float=finite)
    if envelope is not None:
        if type(envelope)!=str or not envelope or kind is not list:raise ValueError('invalid envelope')
        if isinstance(data,dict) and list(data)==[envelope]:data=data[envelope]
    if type(data) is not kind:raise ValueError('wrong root')
    return data
