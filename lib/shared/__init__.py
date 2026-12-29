"""Shared, static packets built from the approved stage8 indexer; no dispatch."""
import hashlib
import json
import re
from pathlib import Path

import runpy
prepare=runpy.run_path(str(Path(__file__).resolve().parents[1]/'indexer/__init__.py'))['prepare']


def _digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf8')
    return hashlib.sha256(data).hexdigest()


def plan(root, entries, cache):
    """Return a conservative union and snapshot revision, or a read fallback."""
    result = {'route': 'read', 'files': {}, 'revision': '', 'parsed': 0}
    if (not isinstance(entries, list) or not entries or
            not all(isinstance(entry, str) for entry in entries) or len(set(entries)) != len(entries)):
        return result
    try:
        calibration = json.loads((Path(__file__).parent / 'calibration.json').read_text(encoding='utf8'))
        if calibration['route'] != 'pack':
            return result
        files, revisions = {}, {}
        for entry in entries:
            if not isinstance(entry, str) or not entry.endswith('.py'):
                return result
            part = prepare(root, entry, cache, symbol='solve', cap=7000)
            result['parsed'] += part['parsed']
            if part['route'] != 'pack':
                return result
            for key, text in part['files'].items():
                if key in files and files[key] != text:
                    return result
                files[key] = text
            revisions[entry] = part['revision']
        result.update(route='pack', files=files, revision=_digest({'entries': revisions, 'files': files}))
    except (OSError, ValueError, KeyError, TypeError):
        return result
    return result


class Team:
    """Issue scoped packets, then accept each worker only on fresh revision."""
    def __init__(self, planned, root, entries, cache):
        if planned.get('route') != 'pack' or not planned.get('files') or not planned.get('revision'):
            raise ValueError('pack required')
        self.root, self.entries, self.cache = root, list(entries), cache
        self.files = dict(planned['files'])
        self.revision = planned['revision']
        self.pending = set()
        self.sent = set()

    def issue(self, header, goal, keys):
        match = re.fullmatch(r'DELEGATE [0-9]+ ([\w.-]+)', header)
        if not match or match[1] in self.sent or not keys or not set(keys) <= self.files.keys():
            raise ValueError('invalid assignment or scope')
        worker = match[1]
        self.sent.add(worker)
        self.pending.add(worker)
        return {'goal': header + '\n' + goal,
                'context': {'revision': self.revision, 'files': {key: self.files[key] for key in keys}}}

    def receive(self, worker, revision):
        if worker not in self.pending or revision != self.revision:
            return False
        current = plan(self.root, self.entries, self.cache)
        if (current.get('route') != 'pack' or current.get('revision') != self.revision or
                current.get('files') != self.files):
            return False
        self.pending.remove(worker)
        return True
