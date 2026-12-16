"""Generated inputs enter discrepancy search without bypassing formal publication gates."""
import unittest
from io import StringIO
from unittest.mock import patch

from local.tools import gap_workflow


class BridgeTests(unittest.TestCase):
    def test_llm_input_option_is_mutually_exclusive_with_external_candidates(self):
        with patch('sys.argv', ['gap_workflow', 'run', '--llm-corpus', '--candidate-file', 'fake.json']), patch('sys.stderr', new=StringIO()):
            with self.assertRaises(SystemExit) as result:
                gap_workflow.main()
        self.assertEqual(result.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
