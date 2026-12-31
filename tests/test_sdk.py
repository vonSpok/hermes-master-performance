import importlib.util
import json
import sys
import unittest
from pathlib import Path
from hermes_sdk import Plugin, ToolCall
from hermes_sdk.testing import FakeServices, TestHost

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('hmp_sdk_test', ROOT / '__init__.py', submodule_search_locations=[str(ROOT)])
hmp = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = hmp
spec.loader.exec_module(hmp)

class SDKTests(unittest.TestCase):
    def test_auto_route_reads_one_small_file_and_packs_local_dependencies(self):
        services = FakeServices(session_id='auto')
        root = services.profile_home / 'data/hmp/snapshots/demo'
        root.mkdir(parents=True)
        (root / 'a.py').write_text('from b import run\n', encoding='utf8')
        (root / 'b.py').write_text('def run(): return 42\n', encoding='utf8')
        with TestHost(hmp.plugin, services=services) as host:
            def prepare(entry, **kw):
                return host.call_tool('prepare_context', {'request': {'snapshot': 'demo', 'entry': entry, 'auto': True, **kw}})
            simple = prepare('b.py')
            self.assertEqual((simple['route'], simple['reason']), ('read', 'single_source'))
            self.assertNotIn('text', simple)
            packet = prepare('a.py')
            self.assertEqual(packet['route'], 'pack', packet)
            self.assertEqual(set(json.loads(packet['text'])), {'a.py', 'b.py'})
            self.assertEqual(prepare('a.py', cap=10)['route'], 'read')

    def test_auto_slice_requires_useful_savings_and_keeps_symbol_helpers(self):
        services = FakeServices(session_id='slice')
        root = services.profile_home / 'data/hmp/snapshots/demo'
        root.mkdir(parents=True)
        entry = root / 'a.py'
        focus = 'def solve(): return helper()\ndef helper(): return 42\n'
        with TestHost(hmp.plugin, services=services) as host:
            def prepare():
                return host.call_tool('prepare_context', {'request': {
                    'snapshot': 'demo', 'entry': 'a.py', 'auto': True, 'symbol': 'solve', 'cap': 512}})
            entry.write_bytes((focus + 'def other(): return 99\n').encode())
            small = prepare()
            self.assertEqual((small['route'], small['reason']), ('read', 'single_source'))
            entry.write_bytes((focus + 'def other(): return ' + repr('x' * 1000) + '\n').encode())
            selected = prepare()
            self.assertEqual(selected['route'], 'slice', selected)
            self.assertEqual(json.loads(selected['text']), {'a.py': focus})
            self.assertEqual(selected['symbol'], 'solve')
            self.assertGreater(selected['saved_bytes'], 1000)

    def test_public_plugin_declarations_and_inline_call(self):
        self.assertIsInstance(hmp.plugin, Plugin)
        self.assertEqual({t.name for t in hmp.plugin.tools}, {'prepare_context', 'finish_context_batch', 'context_stats', 'reconcile_ids'})
        tool = next(t for t in hmp.plugin.tools if t.name == 'prepare_context')
        result = tool.function(ToolCall(session_id='one'), request={'texts': {'a': 'A', 'b': 'B'}, 'required': ['a']})
        self.assertEqual(json.loads(result['text']), {'a': 'A'})
        self.assertEqual(result['omitted'], ['b'])

    def test_adaptive_and_sourced_job_schema_is_discoverable(self):
        tool = next(t for t in hmp.plugin.tools if t.name == 'prepare_context')
        request = tool.schema['parameters']['properties']['request']
        self.assertEqual(request['properties'].get('auto', {}).get('type'), 'boolean')
        self.assertEqual(request['properties'].get('symbol', {}).get('type'), 'string')
        self.assertIn('snapshot', request['properties']['jobs']['description'])
        self.assertIn('finish_context_batch', tool.description)
        self.assertIn('strict receipt only', request['properties']['jobs']['description'].lower())

    def test_oversize_return_consumes_recognized_ticket(self):
        services = FakeServices(session_id='oversize')
        request = {'jobs': [{'id': k, 'goal': k} for k in 'ab'], 'role': 'editor', 'domain': 'demo',
                   'ready': True, 'independent': True, 'external_qa': True}
        with TestHost(hmp.plugin, services=services) as host:
            packet = host.call_tool('prepare_context', {'request': request})
            revision = packet['revision']
            failed = host.call_tool('finish_context_batch', {'revision': revision, 'answer': 'x' * 300000})
            self.assertEqual(failed['reason'], 'invalid_answer')
            replay = host.call_tool('finish_context_batch', {'revision': revision, 'answer': '{"a":"1","b":"2"}'})
            self.assertEqual(replay['reason'], 'unknown_or_expired')

    def test_snapshot_jobs_share_one_packet_and_yield_separate_pending_qa(self):
        services = FakeServices(session_id='batch')
        root = services.profile_home / 'data/hmp/snapshots/demo'
        root.mkdir(parents=True)
        (root / 'a.py').write_bytes(b'from b import run\n')
        (root / 'b.py').write_bytes(b'def run(): return 42  # marker\n')
        (root / 'unrelated.py').write_bytes(b'# unrelated marker\n')
        request = {
            'snapshot': 'demo', 'entry': 'a.py', 'role': 'editor', 'domain': 'demo',
            'ready': True, 'independent': True, 'external_qa': True,
            'jobs': [{'id': k, 'goal': f'Check case {k}'} for k in 'abc'],
        }
        with TestHost(hmp.plugin, services=services) as host:
            def prepare(**kw):
                return host.call_tool('prepare_context', {'request': {**request, **kw}})
            def finish(packet, answer='{"c":"3","a":"1","b":"2"}'):
                return host.call_tool('finish_context_batch', {'revision': packet['revision'], 'answer': answer})
            batch = prepare()
            self.assertEqual(batch['route'], 'jobs', batch)
            instruction, content = batch['text'].split('\n', 1)
            self.assertIn('one JSON object', instruction)
            self.assertEqual(json.loads(content)['context'], {
                'a.py': 'from b import run\n', 'b.py': 'def run(): return 42  # marker\n'})
            self.assertEqual(batch['text'].count('# marker'), 1)
            self.assertNotIn('unrelated', batch['text'])
            alien = hmp.finish_context_batch(ToolCall(session_id='other'), revision=batch['revision'], answer='{}')
            self.assertEqual(alien['reason'], 'unknown_or_expired')
            other_profile = FakeServices(session_id='batch')
            self.addCleanup(other_profile.dispose)
            outsider = hmp.finish_context_batch(ToolCall(session_id='batch', _services=other_profile.to_services()),
                                                 revision=batch['revision'], answer='{}')
            self.assertEqual(outsider['reason'], 'unknown_or_expired')
            self.assertEqual(finish(batch), {'results': {'a': '1', 'b': '2', 'c': '3'}, 'requires_qa': True,
                                             'status': 'pending_qa', 'qa_required': ['a', 'b', 'c']})
            self.assertEqual(finish(batch)['reason'], 'unknown_or_expired')

            stale = prepare()
            (root / 'b.py').write_bytes(b'def run(): return 41  # marker\n')
            self.assertEqual(finish(stale)['reason'], 'stale')
            self.assertEqual(finish(stale)['reason'], 'unknown_or_expired')
            bad = prepare()
            self.assertEqual(finish(bad, '{"a":"1","b":"2","c":"3","a":"4"}')['route'], 'read')
            self.assertEqual(finish(bad)['reason'], 'unknown_or_expired')
            self.assertEqual(finish(prepare(jobs=request['jobs'][:2]), '{"a":"1","b":"2"}')['qa_required'], ['a', 'b'])
            for changes in ({'external_qa': False}, {'independent': False}, {'ready': False},
                            {'entry': '../secret.py'}, {'context': {'manual': 'not from snapshot'}},
                            {'cap': 16}):
                with self.subTest(changes=changes):
                    blocked = prepare(**changes)
                    self.assertEqual(blocked['route'], 'read')
                    self.assertNotIn('revision', blocked)

    def test_sdk_host_calls_snapshot_batches_and_hook(self):
        services = FakeServices(session_id='one')
        root = services.profile_home / 'data/hmp/snapshots/demo'
        root.mkdir(parents=True)
        (root / 'a.py').write_text('from b import run\n', encoding='utf8')
        (root / 'b.py').write_text('def run(): return 42\n', encoding='utf8')
        with TestHost(hmp.plugin, services=services) as host:
            call = host.call_tool
            packet = call('prepare_context', {'request': {'snapshot': 'demo', 'entry': 'a.py'}})
            self.assertEqual(packet['route'], 'code', packet)
            self.assertIn('b.py', json.loads(packet['text']))
            self.assertEqual(call('prepare_context', {'request': {'snapshot':'demo', 'files': {'file':'../secret'}}})['route'], 'read')
            jobs = {'jobs':[{'id':'a','goal':'A'},{'id':'b','goal':'B'}], 'domain':'demo', 'role':'editor', 'ready':True, 'independent':True, 'external_qa':True}
            batch = call('prepare_context', {'request': jobs})
            args = {'revision': batch['revision'], 'answer': '{"a":"1","b":"2"}'}
            alien = hmp.finish_context_batch(ToolCall(session_id='other'), **args)
            self.assertEqual(alien['route'], 'read')
            self.assertEqual(call('finish_context_batch', args), {'results': {'a':'1','b':'2'}, 'requires_qa': True})
            self.assertEqual(call('finish_context_batch', args)['route'], 'read')
            self.assertEqual(call('reconcile_ids', {'expected':[1,2], 'groups':[[1],[2]]}), {'missing':[], 'duplicate':[], 'unexpected':[]})
            host.fire_hook('post_tool_call', {'tool_name':'read_file', 'args':{}, 'result':'private', 'session_id':'one'})
            stats = call('context_stats', {})
            self.assertEqual(stats['read_calls'], 1)
            self.assertEqual(stats['validated_batches'], 1)
            self.assertNotIn('private', str(stats))
            self.assertEqual(stats['plugin'], '10.6.0')

    def test_legacy_adapter_batch_return_shape_is_preserved(self):
        services = FakeServices(session_id='adapters')
        root = services.profile_home / 'data/hmp/snapshots/demo'
        root.mkdir(parents=True)
        stub = 'from shared import run as apply\n\ndef solve(rows):\n    raise NotImplementedError\n'
        (root / 'shared.py').write_bytes(b'def run(rows) -> list:\n    return rows\n')
        items = []
        for name in ('one.py', 'two.py'):
            (root / name).write_bytes(stub.encode())
            items.append({'entry': name, 'domain': 'demo', 'goal': 'Give rows to apply', 'opaque': True})
        with TestHost(hmp.plugin, services=services) as host:
            packet = host.call_tool('prepare_context', {'request': {'snapshot': 'demo', 'items': items,
                                    'ready': True, 'independent': True, 'external_qa': True}})
            self.assertEqual(packet['route'], 'adapters', packet)
            result = host.call_tool('finish_context_batch', {'revision': packet['revision'],
                                    'answer': 'return apply(rows)\n# NEXT\nreturn apply(rows)'})
            expected = stub.replace('raise NotImplementedError', 'return apply(rows)')
            self.assertEqual(result, {'results': {'one.py': expected, 'two.py': expected}, 'requires_qa': True})