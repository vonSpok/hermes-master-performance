from test_sdk import hmp
from hermes_sdk.testing import FakeServices, TestHost
import unittest
import hashlib


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Early(unittest.TestCase):
    def test_exact_root_only(self):
        services = FakeServices(session_id='trial')
        root = services.profile_home / 'data/hmp/snapshots/demo'
        root.mkdir(parents=True)
        (root / 'a.py').write_bytes(b'from b import fee\n')
        fee = root / 'b.py'
        fee.write_bytes(b'fee=45\n')
        event = dict(session_id='trial', user_message='resolve', platform='cli',
                     is_first_turn=True, conversation_history=[], model='test-model')
        with TestHost(hmp.plugin, services=services) as host:
            def fire(**kw):
                return [v for v in host.fire_hook('pre_llm_call', {**event, **kw}) if v]
            req = dict(snapshot='demo', entry='a.py', auto=True)
            packet = host.call_tool('prepare_context', {'request': req})
            self.assertEqual(packet['route'], 'pack')
            self.assertFalse(fire())
            approval = dict(session='trial', task_sha256=sha('resolve'), model='test-model',
                            text_sha256=sha(packet['text']), request=req)
            services.settings.set('early', approval)
            self.assertEqual(len(fire()), 1)
            self.assertIn(packet['text'], fire()[0]['context'])
            self.assertIn('Do not reread', fire()[0]['context'])
            for change in (dict(session_id='other'), dict(is_first_turn=False),
                           dict(parent_session_id='other'), dict(user_message='resolve!'),
                           dict(platform='telegram'), dict(model='other'), dict(user_message=[])):
                self.assertFalse(fire(**change))
            fee.write_bytes(b'fee=46\n')
            self.assertFalse(fire())
            fee.write_bytes(b'fee=45\n')
            for bad in (None, {}, dict(approval, request=dict(req, root='other')),
                        dict(approval, request=dict(req, snapshot='../demo')),
                        dict(approval, request=dict(req, auto=False)), dict(approval, request={})):
                services.settings.set('early', bad)
                self.assertFalse(fire())