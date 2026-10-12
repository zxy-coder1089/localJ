import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from local.harness import identity


class ImageResolutionTest(unittest.TestCase):
    def setUp(self):
        identity._resolve_image.cache_clear()
        self.addCleanup(identity._resolve_image.cache_clear)

    def response(self, code, text):
        return SimpleNamespace(returncode=code, stdout=text, stderr="not found" if code else "")

    def test_tag_failure_only_accepts_independently_verified_id_and_tag(self):
        digest = "sha256:" + "b" * 64
        replies = [self.response(1, ""), self.response(0, digest),
                   self.response(0, json.dumps([{"Id": digest, "RepoTags": ["local-judge:1"]}]))]
        with patch.object(subprocess, "run", side_effect=replies) as run:
            self.assertEqual(identity._resolve_image("local-judge:1"), digest)
            self.assertEqual(run.call_count, 3)

    def test_inventory_id_without_matching_tag_is_not_evidence(self):
        digest = "sha256:" + "b" * 64
        replies = [self.response(1, ""), self.response(0, digest),
                   self.response(0, json.dumps([{"Id": digest, "RepoTags": ["other:1"]}]))] * 3
        with patch.object(subprocess, "run", side_effect=replies), patch("time.sleep"):
            with self.assertRaises(identity.ImageUnavailable):
                identity._resolve_image("local-judge:1")
