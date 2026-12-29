"""Static, conservative indexing of an approved source snapshot; see README.md."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import stat
import sys


_VERSION = 'hmp10-1-'+sys.version.split()[0]


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _safe(root, key, missing=False):
    if not isinstance(key, str) or not key or '\\' in key or ':' in key:
        raise ValueError('invalid path')
    parts = key.split('/')
    if any(p in ('', '.', '..') or getattr(os.path, 'isreserved', lambda _: False)(p) for p in parts):
        raise ValueError('invalid path')
    p = root
    for part in parts:
        p = p / part
        try:
            s = p.lstat()
        except FileNotFoundError:
            if missing:
                return None
            raise
        if stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 1024:
            raise ValueError('link')
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        raise ValueError('not a regular file')
    return p


def _python(raw):
    tree = ast.parse(raw)
    imports = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and ((isinstance(n.func, ast.Name) and n.func.id in ('__import__', 'eval', 'exec')) or (isinstance(n.func, ast.Attribute) and n.func.attr == 'import_module')):
            raise ValueError('dynamic import')
        if isinstance(n, ast.ImportFrom) and any(a.name in ('import_module','__import__','exec','eval') for a in n.names):
            raise ValueError('dynamic import alias')
        if isinstance(n, ast.Import):
            imports.extend([{'module': a.name, 'level': 0, 'names': []} for a in n.names])
        elif isinstance(n, ast.ImportFrom):
            imports.append({'module': n.module or '', 'level': n.level, 'names': [a.name for a in n.names]})
    nodes = []
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([n.lineno] + [d.lineno for d in n.decorator_list])
            nodes.append([n.name, start, n.end_lineno, sorted({x.id for x in ast.walk(n) if isinstance(x, ast.Name)})])
    retained = sorted({x.id for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for x in ast.walk(n) if isinstance(x, ast.Name)})
    uncertain = any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and (n.decorator_list or (isinstance(n, ast.ClassDef) and (n.bases or n.keywords or any(not isinstance(v,(ast.Pass,ast.FunctionDef,ast.AsyncFunctionDef)) for v in n.body))) or getattr(n, 'type_params', [])) for n in tree.body)
    uncertain = uncertain or any((isinstance(n,ast.Name) and n.id in ('globals','locals','vars','getattr','__dict__')) or (isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and (n.decorator_list or n.args.defaults or any(n.args.kw_defaults))) for n in ast.walk(tree))
    return {'imports': imports, 'nodes': nodes, 'retained': retained, 'uncertain': uncertain}


def _slice(source, metadata, symbol):
    if not symbol:
        return source
    nodes = metadata['nodes']
    if not any(n[0] == symbol for n in nodes):
        raise ValueError('unknown symbol')
    if metadata['uncertain']:
        return source
    needed = {symbol} | set(metadata['retained'])
    while True:
        more = needed | {dep for name, _, _, deps in nodes if name in needed for dep in deps}
        if more == needed:
            break
        needed = more
    lines = list(io.StringIO(source, newline=''))
    for name, start, end, _ in nodes:
        if name not in needed:
            for i in range(start - 1, end):
                lines[i] = ''
    return ''.join(lines)


def prepare(root, entry, cache, symbol=None, cap=7000, *, adaptive=False):
    parsed = 0
    revision = ''
    try:
        if not isinstance(root, Path) or not root.is_absolute() or root.resolve() != root or not root.is_dir():
            raise ValueError('root')
        if not isinstance(cache, Path) or not cache.is_absolute() or cache.resolve() != cache or cache == root or root in cache.parents:
            raise ValueError('cache')
        if type(cap) is not int or not 0 < cap <= 65536 or (symbol is not None and (not isinstance(symbol, str) or not symbol.isidentifier())):
            raise ValueError('arguments')
        if cache.exists():
            s = cache.lstat()
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or getattr(s, 'st_file_attributes', 0) & 1024:
                raise ValueError('cache link')
        conn = sqlite3.connect(str(cache))
        try:
            conn.execute('CREATE TABLE IF NOT EXISTS source (root TEXT, path TEXT, version TEXT, digest TEXT, metadata TEXT, PRIMARY KEY(root,path,version))')
            files, visited = {}, set()
            total = 0
            hashes={}
            full_entry = None
            def visit(key):
                nonlocal parsed, total, full_entry
                if key in visited:
                    return
                if len(visited) >= 32:
                    raise ValueError('too many files')
                p = _safe(root, key)
                visited.add(key)
                with p.open('rb') as f:
                    raw = f.read(262145)
                total += len(raw)
                if total > 262144 or b'\0' in raw:
                    raise ValueError('size')
                source = raw.decode('utf8')
                digest = hashes[key] = _hash(raw)
                row = conn.execute('SELECT digest, metadata FROM source WHERE root=? AND path=? AND version=?', (str(root), key, _VERSION)).fetchone()
                if row and row[0] == digest:
                    metadata = json.loads(row[1])
                else:
                    if not key.endswith('.py'):raise ValueError('use Project for non-Python')
                    metadata = _python(source)
                    parsed += 1
                    conn.execute('INSERT OR REPLACE INTO source VALUES (?,?,?,?,?)', (str(root), key, _VERSION, digest, json.dumps(metadata)))
                files[key] = _slice(source, metadata, symbol if key == entry else None)
                if adaptive and symbol and key == entry:
                    full_entry = source
                def module_path(module):
                    stem = module.replace('.', '/')
                    matches = [name for name in (stem + '.py', stem + '/__init__.py') if _safe(root, name, True)]
                    if len(matches)>1:
                        raise ValueError('ambiguous module')
                    return matches[0] if matches else None
                for imp in metadata['imports']:
                    module = imp['module']
                    if imp['level']:
                        package = key.split('/')[:-1]
                        if imp['level'] > len(package):
                            raise ValueError('relative import escapes')
                        package = package[:len(package) - imp['level'] + 1]
                        module = '.'.join(package + ([module] if module else []))
                    if not module:
                        raise ValueError('relative root')
                    path = module_path(module)
                    if path is None:
                        if not imp['level'] and module.split('.')[0] in sys.stdlib_module_names:
                            continue
                        raise ValueError('unresolved import')
                    components = module.split('.')
                    for i in range(1, len(components) + 1):
                        init = '/'.join(components[:i]) + '/__init__.py'
                        if _safe(root, init, True):
                            visit(init)
                    visit(path)
                    for name in imp['names']:
                        if name == '*':
                            raise ValueError('star import')
                        child = module_path(module + '.' + name)
                        if child:
                            visit(child)
            visit(entry)
            def encode():
                return json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf8')
            encoded = encode()
            saved = 0
            if full_entry is not None and full_entry != files[entry]:
                sliced, files[entry] = files[entry], full_entry
                full = encode()
                delta = len(full) - len(encoded)
                if delta >= 128 and delta * 4 >= len(full):
                    files[entry], saved = sliced, delta
                else:
                    encoded = full
            if len(encoded) > cap:
                raise ValueError('output size')
            revision = _hash(encoded+json.dumps(hashes,sort_keys=True).encode())
            conn.commit()
            result = {'files': files, 'revision': revision, 'parsed': parsed, 'route': 'pack'}
            if adaptive:
                result['saved_bytes'] = saved
            return result
        finally:
            conn.close()
    except (ValueError, OSError, SyntaxError, UnicodeError, sqlite3.Error, RecursionError, TypeError, KeyError, AttributeError):
        return {'files': {}, 'revision': revision, 'parsed': parsed, 'route': 'read'}