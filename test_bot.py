import unittest, tempfile, json, sqlite3
from pathlib import Path
from unittest.mock import patch
import bot
class Tests(unittest.TestCase):
    def test_import_and_ranks(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bot,"DATA",Path(tmp)/"data"):
            c=bot.db()
            a="spotify:track:"+"A"*22
            b="spotify:track:"+"B"*22
            def row(ts,uri,ms=60000):
                return {"ts":ts,"spotify_track_uri":uri,"ms_played":ms,"master_metadata_track_name":uri[-1],"master_metadata_album_artist_name":"Test"}
            f=Path(tmp)/"Streaming_History_Audio_0.json"
            f.write_text(json.dumps([row("2026-11-01T12:00:00Z",a),row("2026-11-29T12:00:00Z",a),row("2026-12-01T12:00:00Z",b),row("2026-12-02T12:00:00Z",b,1000)]))
            bot.import_history(c,[f],30000); bot.import_history(c,[f],30000)
            self.assertEqual(c.execute("select count(*) from plays").fetchone()[0],3)
            self.assertEqual(bot.ranking(c,0,10)[0][0:4],(a,"Test","A",2))
            self.assertEqual(bot.ranking(c,7,10,bot.epoch("2026-12-03T12:00:00Z"))[0][0],b)
            c.close()
    def test_journal_dedup_and_separation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bot,"DATA",Path(tmp)/"data"):
            c=bot.db()
            uri="spotify:track:"+"A"*22
            track={"uri":uri,"name":"Example","artists":[{"name":"Artist"}],"album":{"name":"Album"}}
            events=[{"track":track,"played_at":"2026-12-03T00:00:00.123Z"},{"track":track,"played_at":"2026-12-03T00:04:00.123Z"}]
            class API:
                def call(self,path,params): return {"items":events,"next":None}
            bot.collect_journal(c,API()); bot.collect_journal(c,API())
            self.assertEqual(c.execute("SELECT count(*) FROM spotify_journal").fetchone()[0],2)
            self.assertEqual(bot.ranking(c,0,10),[])
            path=Path(tmp)/"journal.csv"; bot.export_journal(c,path)
            self.assertIn("Album",path.read_text(encoding="utf-8-sig"))
            c.close()
    def test_empty_does_not_modify(self):
        with patch.object(bot.Spotify,"__init__",lambda _:None), patch.object(bot.Spotify,"call") as call:
            bot.Spotify().update("a","Test",[],"")
            call.assert_not_called()
if __name__=="__main__": unittest.main()

