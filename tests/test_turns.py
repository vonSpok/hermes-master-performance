import json
import unittest

from test_sdk import hmp


class TurnPolicyTests(unittest.TestCase):
    def test_shared_answer_precedes_optional_receipt_and_costs_are_estimates(self):
        prompt = hmp.PROMPT.lower()
        self.assertIn('one shared answer', prompt)
        self.assertIn('optional receipt', prompt)
        self.assertIn('sequential model turns', prompt)
        self.assertIn('discovery', prompt)
        self.assertIn('parallel tool calls', prompt)
        self.assertIn('unknown', prompt)
        self.assertIn('strict', prompt)
        self.assertIn('qa', prompt)

    def test_permanent_prompt_and_tool_schemas_are_compact(self):
        schemas = [tool.schema for tool in hmp.plugin.tools]
        encoded = json.dumps(schemas, separators=(',', ':'), ensure_ascii=False).encode()
        self.assertLess(len(hmp.PROMPT.encode()), 482)
        self.assertLess(len(encoded), 5000)