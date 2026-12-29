from collections import Counter

def reconcile_ids(expected,groups):
    """Report missing, duplicate (including unknown), and unexpected integer IDs."""
    def validated(ids):
        if not isinstance(ids,(list,tuple,range)) or any(type(i) is not int for i in ids):
            raise ValueError('expected integer IDs')
        return ids
    want=set(validated(expected))
    if not want or len(want)!=len(expected):raise ValueError('invalid expected IDs')
    counts=Counter(i for group in groups for i in validated(group))
    return [sorted(want-counts.keys()),sorted(i for i,n in counts.items() if n>1),sorted(counts.keys()-want)]
