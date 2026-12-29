"""Bounded Python adapter work. Caller owns authorization, fresh process and external QA."""
import ast,re,textwrap
from pathlib import Path
import runpy
plan=runpy.run_path(str(Path(__file__).resolve().parent/'shared/__init__.py'))['plan']
class Batch:
    def __init__(self,root,items,cache):
        if not 2<=len(items)<=3 or len({r['domain'] for r in items})!=1 or not items[0]['domain']:
            raise ValueError('one authorized domain, two or three items')
        self.entries=[r['entry'] for r in items]
        self.args=root,self.entries,cache
        packet=plan(*self.args)
        if packet['route']!='pack':raise ValueError('read separately')
        self.parsed=packet['parsed'];self.rev=packet['revision'];self.done=False;self.headers={};parts=[]
        files=packet['files']
        for key,r in zip(self.entries,items):
            if r['opaque'] is not True or not r['goal'].strip() or not re.fullmatch(r'[a-zA-Z_]\w*\.py',key):raise ValueError('not a standalone adapter')
            src=files[key].replace('\r\n','\n');imp=ast.parse(src).body[0]
            if not isinstance(imp,ast.ImportFrom) or imp.level or len(imp.names)!=1 or imp.names[0].asname!='apply':raise ValueError('import')
            h=ast.unparse(imp)+'\n\ndef solve(rows):\n'
            if (root/key).read_bytes()!=files[key].encode('utf8') or src.strip()!=h+'    raise NotImplementedError':
                raise ValueError('would discard code')
            mod=imp.module+'.py'
            if mod not in files:raise ValueError('dependency')
            f=[n for n in ast.parse(files[mod]).body if isinstance(n,ast.FunctionDef) and n.name==imp.names[0].name]
            if len(f)!=1 or not f[0].returns or f[0].decorator_list:raise ValueError('no static contract')
            self.headers[key]=h;parts.append(key+' '+h+ast.unparse(f[0].returns)+' '+r['goal'])
        n='three' if len(items)==3 else 'two'
        self.prompt=f'Implement {n} Python 3.12 solve(rows) functions in order. Each has its own imported apply. Return ONLY {n} function bodies (omit signatures, imports, fences), separated by a line exactly # NEXT. No tools. Return types shown are for apply.\n'+'\n'.join(parts)
        if len(self.prompt.encode())>7000:raise ValueError('budget')
    def finish(self,answer):
        if self.done:raise ValueError('already returned')
        self.done=True
        if not isinstance(answer,str) or len(answer)>16000:raise ValueError('answer')
        current=plan(*self.args)
        if current['route']!='pack' or current['revision']!=self.rev:raise ValueError('stale')
        answer=re.sub(r'^```(?:python|py)?\s*\n|\n```$','',answer.strip())
        parts=re.split(r'^\s*# NEXT\s*$',answer,flags=re.M)
        if len(parts)!=len(self.entries):raise ValueError('count')
        out={}
        for k,v in zip(self.entries,parts):
            s=self.headers[k]+textwrap.indent(textwrap.dedent(v.strip('\r\n')),'    ')+'\n'
            try:
                t=ast.parse(s)
            except IndentationError as error:
                # The message transport can trim only the first line's indentation.
                if k!=self.entries[0] or error.msg!='unexpected indent' or error.lineno!=5:
                    raise ValueError('invalid body') from error
                raw=v.strip('\r\n')
                if raw[0].isspace() or not all(not line.strip() or line.startswith('    ') for line in raw.splitlines()[1:]):
                    raise ValueError('ambiguous indentation') from error
                s=self.headers[k]+'    '+raw+'\n'
                t=ast.parse(s)
            if len(t.body)!=2 or not any(isinstance(n,ast.Call) and getattr(n.func,'id',None)=='apply' for n in ast.walk(t)):raise ValueError('missing call')
            out[k]=s
        return out  # untrusted strings, never run on host
