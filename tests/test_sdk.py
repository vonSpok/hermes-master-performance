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
    def test_public_plugin_declarations_and_inline_call(self):
        self.assertIsInstance(hmp.plugin, Plugin)
        self.assertEqual({t.name for t in hmp.plugin.tools}, {'prepare_context', 'finish_context_batch', 'context_stats', 'reconcile_ids'})
        tool = next(t for t in hmp.plugin.tools if t.name == 'prepare_context')
        result = tool.function(ToolCall(session_id='one'), request={'texts': {'a': 'A', 'b': 'B'}, 'required': ['a']})
        self.assertEqual(json.loads(result['text']), {'a': 'A'})
        self.assertEqual(result['omitted'], ['b'])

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
            self.assertEqual(stats['plugin'], '10.2.0')
