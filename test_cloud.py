import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
import cloud
class StateTest(unittest.TestCase):
    def test_roundtrip_and_no_unnecessary_rewrite(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); state=root/"state"
            config=root/"config.json"; auth=root/"data"/"spotify-token.json"
            auth.parent.mkdir()
            config.write_bytes(b'{"client_id":"demo"}')
            auth.write_bytes(b'{"refresh_token":"fake-secret"}')
            cipher=Fernet(Fernet.generate_key())
            with patch.object(cloud,"STATE",state),patch.object(cloud,"FILES",{"config":config,"auth":auth}):
                cloud.seal(cipher); first=(state/"auth.enc").read_bytes()
                self.assertNotIn(b"fake-secret",first)
                cloud.seal(cipher); self.assertEqual(first,(state/"auth.enc").read_bytes())
                config.unlink();auth.unlink();cloud.restore(cipher)
                self.assertEqual(auth.read_bytes(),b'{"refresh_token":"fake-secret"}')
if __name__=="__main__": unittest.main()

