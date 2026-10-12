import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local.tools import gen_status_table as status


class StatusTableTest(unittest.TestCase):
    def test_environment_changes_do_not_change_checked_data_and_zero_is_na(self):
        zero = {"N": 0, "TP": 0, "FN": 0, "FP": 0, "TN": 0, "klass": {},
                "no_lc": 0, "false_ac_by_lc": {}, "false_wa_by_local": {},
                "coverage": {"unverifiable": 3}}
        with tempfile.TemporaryDirectory() as folder, patch.object(status, "REPO", Path(folder)), \
             patch.object(status, "metrics", return_value=zero), \
             patch.object(status, "corpus_stats", return_value={"cases": 1, "problems": 1}), \
             patch.object(status, "golden_stats", return_value={"lines": 0, "accepted": 0, "fingerprints": []}), \
             patch.object(status, "fingerprint", side_effect=["first-image", "second-image"]), \
             patch.object(status, "_image", return_value="image"), \
             patch.object(status, "_git", return_value=""):
            first, second = status.render(), status.render()
        def data(text):
            return text.split(status.BEGIN_DATA)[1].split(status.END_DATA)[0]
        self.assertEqual(data(first), data(second))
        self.assertNotEqual(first, second)
        self.assertIn("不适用（分母为零）", data(first))
