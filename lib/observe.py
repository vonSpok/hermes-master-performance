"""Read-only metadata diagnostics. No network or prompt content output."""
import json,sqlite3,time,hashlib,zipfile,statistics,collections
from pathlib import Path
from contextlib import closing

def assess(x,now):
    if 'current' not in x:return 'no-current-store'
    t=x['current']
    if t is None:return 'empty'
    if t>now:return 'clock-error'
    return 'fresh' if now-t<=900 else 'stale'

def merge(intervals):
    total=0;end=float('-inf')
    for a,b in sorted(intervals):
        if a>b:raise ValueError('reversed')
        total+=max(0,b-max(end,a));end=max(end,b)
    return total

