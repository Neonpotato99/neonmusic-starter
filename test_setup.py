import unittest
from unittest.mock import patch
import setup_once

class SetupTests(unittest.TestCase):
    def test_refuses_public_repo(self):
        root = setup_once.cloud.ROOT.as_posix()
        with patch.object(setup_once.shutil, "which", return_value="/bin/test"), patch.object(setup_once, "command", side_effect=[root, "https://github.com/example/starter.git", '{"visibility":"PUBLIC","nameWithOwner":"example/starter","defaultBranchRef":{"name":"main"}}']) as command:
            with self.assertRaisesRegex(RuntimeError, "non-private"):
                setup_once.deploy()
            self.assertEqual(command.call_count, 3)

