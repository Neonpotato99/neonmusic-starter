"""Generate an encrypted offline dashboard from the current private database."""
import gzip, json, re, sqlite3
from pathlib import Path

ROOT=Path(__file__).resolve().parent
MARKER="__ROTATION_ENCRYPTED_PAYLOAD__"
MAX_ROWS=10000

def render_dashboard(cipher, db_path, playlist_path, output, template=None):
    db_path,playlist_path,output=map(Path,(db_path,playlist_path,output))
    if not db_path.exists(): return
    with sqlite3.connect(db_path) as c:
        journal=c.execute("SELECT played_at,uri,artist,title,album FROM spotify_journal ORDER BY ts_ms DESC,uri LIMIT ?",(MAX_ROWS,)).fetchall()
        history=c.execute("SELECT ts,uri,artist,title,source FROM plays ORDER BY ts DESC,uri LIMIT ?",(MAX_ROWS,)).fetchall()
    registry=json.loads(playlist_path.read_text(encoding="utf-8")) if playlist_path.exists() else {}
    payload=json.dumps({"version":1,"journal":journal,"history":history,"playlists":{k:v.get("id") for k,v in registry.items()},"limit":MAX_ROWS},ensure_ascii=False,separators=(",",":")).encode()
    html=(Path(template) if template else ROOT/"dashboard-template.html").read_text(encoding="utf-8")
    old=output.read_text(encoding="utf-8") if output.exists() else ""
    match=re.search(r'id="encrypted-data">([A-Za-z0-9_=-]+)</script>',old)
    if match:
        try:
            if gzip.decompress(cipher.decrypt(match[1].encode()))==payload:
                new=html.replace(MARKER,match[1])
                if new==old: return
                token=match[1]
            else: token=cipher.encrypt(gzip.compress(payload,mtime=0)).decode()
        except Exception:
            token=cipher.encrypt(gzip.compress(payload,mtime=0)).decode()
    else: token=cipher.encrypt(gzip.compress(payload,mtime=0)).decode()
    output.parent.mkdir(exist_ok=True,parents=True)
    tmp=output.with_suffix(".tmp")
    tmp.write_text(html.replace(MARKER,token),encoding="utf-8")
    tmp.replace(output)
    print("Encrypted listening dashboard refreshed.")

