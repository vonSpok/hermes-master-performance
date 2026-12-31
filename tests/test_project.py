from test_sdk import hmp
from hermes_sdk.testing import FakeServices, TestHost
from hashlib import sha256
import unittest


class Project(unittest.TestCase):
    def setUp(self):
        self.s = FakeServices(session_id='root')
        self.root = self.s.profile_home / 'data/hmp/snapshots/demo'
        self.root.mkdir(parents=True)
        files = {'main.py': b'from fee import price\n', 'fee.py': b'price=19\n'}
        for name, data in files.items():
            (self.root / name).write_bytes(data)
        pins = {name: sha256(data).hexdigest() for name,data in files.items()}
        self.spec = dict(session='root', model='model', platform='desktop', snapshot='demo',
                         entry='main.py', files=pins, max_ms=500, children=True)
        self.host = self.enterContext(TestHost(hmp.plugin, services=self.s))
        self.s.settings.set('project', self.spec)

    def fire(self, **kw):
        e = dict(session_id='root', user_message='Implement adapter in main.py',
                 platform='desktop', is_first_turn=True, conversation_history=[], model='model')
        result = [x['context'] for x in self.host.fire_hook('pre_llm_call', {**e, **kw}) if x]
        self.assertLessEqual(len(result), 1)
        return ''.join(result)

    def test_automatic(self):
        self.assertIn('price=19', self.fire())
        self.assertIn('price=19', self.fire(user_message='Исправь main.py'))
        for change in (dict(platform='cli'),dict(platform='local'),dict(model='unknown'),
                       dict(session_id='other'),dict(user_message='Talk about main.py'),
                       dict(user_message='Review ../main.py'),dict(user_message='Implement other.py'),
                       dict(is_first_turn=False),dict(parent_session_id='foreign')):
            self.assertFalse(self.fire(**change))
        (self.root / 'fee.py').write_bytes(b'price=20\n')
        self.assertFalse(self.fire())
    def test_skip_unneeded_sources_before_io(self):
        from unittest.mock import patch
        for q in ('Review main.py without reading source files',
                  'Implement a spec for main.py. Do not use the snapshot.',
                  'Проверь описание main.py без исходников',
                  'Fix main.py in snapshot: other', 'Test main.py snapshot=`demo2`',
                  'Review main.py snapshot demo.old', 'Fix main.py snapshot demo and snapshot: other'):
            with self.subTest(q=q), patch.object(hmp.core, 'local') as read:
                self.assertFalse(self.fire(user_message=q))
                read.assert_not_called()
        self.assertIn('price=19', self.fire(user_message='Fix main.py in snapshot: `demo`.'))
        child = dict(session_id='kid', parent_session_id='root', platform='subagent')
        self.assertFalse(self.fire(**child, user_message='QA main.py without source code'))
        self.assertTrue(self.fire(**child, user_message='QA main.py'))

    def test_child(self):
        child = dict(session_id='kid',parent_session_id='root',platform='subagent',user_message='QA main.py')
        self.assertFalse(self.fire(**child))
        self.assertTrue(self.fire())
        (self.root/'fee.py').unlink()
        self.assertIn('price=19',self.fire(**child))
        for change in (dict(model='other'),dict(parent_session_id='other'),dict(platform='cli'),
                       dict(user_message='QA unrelated.py'),dict(user_message='QA main.py [no-hmp]')):
            self.assertFalse(self.fire(**{**child,**change}))
        self.s.settings.set('project',dict(self.spec,children=False))
        self.assertFalse(self.fire(**child))

    def test_cost(self):
        from unittest.mock import patch
        import time
        original=hmp.core.local
        def slow(*args):
            time.sleep(.015)
            return original(*args)
        self.s.settings.set('project',dict(self.spec,max_ms=2))
        with patch.object(hmp.core,'local',side_effect=slow) as access:
            self.assertFalse(self.fire())
            self.assertFalse(self.fire())
            self.assertLessEqual(access.call_count,1)
        stats=hmp.state.stats({},'root')
        self.assertGreaterEqual(stats['prep_us'],2000)
        self.assertEqual(stats['cooldown'],1)

    def test_group(self):
        self.assertIn('one local',hmp.PROMPT.lower())
        def read(path):
            return self.host.call_tool('prepare_context',{'request':{'snapshot':'demo','files':{'a':'main.py','b':path}}})
        self.assertIn('price=19',read('fee.py')['text'])
        self.assertNotIn('price=19',str(read('../fee.py')))

    def test_unsafe_or_ambiguous(self):
        for change in (dict(entry='../main.py'),dict(files={'main.py':self.spec['files']['main.py']}),
                       dict(max_ms=True),dict(extra='bad'),dict(snapshot='..'),dict(children=1)):
            self.s.settings.set('project',dict(self.spec,**change))
            self.assertFalse(self.fire())
        self.s.settings.set('project',self.spec)
        for q in ['Fix main.py [no-hmp]','Implement main.py snapshot different','Fix /main.py','Review main.py.bak']:
            self.assertFalse(self.fire(user_message=q))
        self.s.settings.set('early',{})
        self.assertFalse(self.fire())

    def test_expiry_and_later_turn(self):
        from unittest.mock import patch
        child=dict(session_id='kid',parent_session_id='root',platform='subagent')
        self.assertTrue(self.fire())
        with patch.object(hmp.project,'monotonic',return_value=10**15):
            self.assertFalse(self.fire(**child))
        self.assertTrue(self.fire())
        self.assertFalse(self.fire(is_first_turn=False))
        self.assertFalse(self.fire(**child))

    def test_desktop_local(self):
        self.s.session.surface = 'desktop'
        self.assertTrue(self.fire(platform='local'))
        self.assertFalse(self.fire(platform='telegram'))
