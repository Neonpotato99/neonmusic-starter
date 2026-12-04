"""Rotation: personal playlist updater, Python 3.10+, no dependencies."""
import argparse, base64, csv, hashlib, json, os, re, secrets, sqlite3, sys, time, webbrowser, zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CONFIG = ROOT / "config.json"
REDIRECT = "http://127.0.0.1:8766/callback"
SCOPES = "user-top-read playlist-modify-private playlist-read-private user-read-recently-played"
API = "https://api.spotify.com/v1"
TOKEN = "https://accounts.spotify.com/api/token"
URI = re.compile(r"^spotify:track:[A-Za-z0-9]{22}$")
DEFAULT = {"client_id":"","listenbrainz_username":"","listenbrainz_token":"","min_ms_played":30000,
           "sync_minutes":60,"spotify_journal":False,"history_playlists":[{"key":"lifetime","name":"Neon Music | All-Time Top 100","days":0,"limit":100},
              {"key":"week","name":"Neon Music | Weekly Top 50","days":7,"limit":50},
              {"key":"month","name":"Neon Music | Monthly Top 100","days":30,"limit":100}],
           "spotify_top_playlists":[{"key":"short","name":"Neon Music | Spotify - 4 Weeks","range":"short_term","limit":50},
              {"key":"medium","name":"Neon Music | Spotify - 6 Months","range":"medium_term","limit":50},
              {"key":"long","name":"Neon Music | Spotify - 1 Year","range":"long_term","limit":50}]}
def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2), encoding="utf-8")
    try: tmp.chmod(0o600)
    except OSError: pass
    tmp.replace(path)
def config():
    if not CONFIG.exists(): save_json(CONFIG, DEFAULT)
    return {**DEFAULT, **read_json(CONFIG)}
def db():
    DATA.mkdir(exist_ok=True)
    c = sqlite3.connect(DATA/"history.sqlite")
    c.executescript("""CREATE TABLE IF NOT EXISTS plays(
       ts INTEGER NOT NULL, uri TEXT NOT NULL, artist TEXT NOT NULL, title TEXT NOT NULL,
       source TEXT NOT NULL, PRIMARY KEY(ts,uri,source));
       CREATE INDEX IF NOT EXISTS time_idx ON plays(ts);
       CREATE TABLE IF NOT EXISTS spotify_journal(
          played_at TEXT NOT NULL, ts_ms INTEGER NOT NULL, uri TEXT NOT NULL,
          artist TEXT NOT NULL, title TEXT NOT NULL, album TEXT NOT NULL,
          PRIMARY KEY(ts_ms,uri));
       CREATE INDEX IF NOT EXISTS journal_time ON spotify_journal(ts_ms);
       CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
       CREATE TABLE IF NOT EXISTS matches(artist TEXT,title TEXT,uri TEXT,PRIMARY KEY(artist,title));
    """)
    return c
def meta(c,key,default="0"):
    row=c.execute("SELECT value FROM meta WHERE key=?",(key,)).fetchone()
    return row[0] if row else default
def setmeta(c,key,value):
    c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)",(key,str(value)))
def epoch(s): return int(datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())
def records(path):
    path=Path(path)
    if path.is_dir():
        for f in sorted(path.rglob("*.json")):
            yield from records(f)
    elif path.suffix.lower()==".zip":
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.lower().endswith(".json") and "streaming_history_audio" in name.lower():
                    yield from json.loads(z.read(name))
    elif path.suffix.lower()==".json":
        payload=json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(payload,list): yield from payload
    else: raise ValueError("Use an Extended Streaming History ZIP, folder, or JSON file.")
def import_history(c, paths, minimum):
    latest=int(meta(c,"export_cutoff")); seen=valid=0; before=c.total_changes
    with c:
        for path in paths:
            for r in records(path):
                if not isinstance(r,dict) or not r.get("ts"): continue
                seen+=1
                ts=epoch(r["ts"]); latest=max(latest,ts)
                uri=r.get("spotify_track_uri") or ""
                if not URI.fullmatch(uri) or int(r.get("ms_played") or 0)<minimum: continue
                valid+=1
                c.execute("INSERT OR IGNORE INTO plays VALUES(?,?,?,?,?)",
                    (ts,uri,r.get("master_metadata_album_artist_name") or "",r.get("master_metadata_track_name") or "","export"))
        if not seen: raise ValueError("No extended streaming records found. Request Extended Streaming History, not Account Data.")
        added=c.total_changes-before
        setmeta(c,"export_cutoff",latest)
        # A later historical export takes precedence over overlapping scrobbles.
        c.execute("DELETE FROM plays WHERE source='listenbrainz' AND ts<=?",(latest,))
    print(f"Imported {added:,} new plays ({valid:,} qualifying records, {seen:,} examined). Export cutoff: {datetime.fromtimestamp(latest,timezone.utc).date()}.")
def request(url,method="GET",headers=None,body=None):
    for attempt in range(5):
        try:
            with urlopen(Request(url,data=body,headers=headers or {},method=method),timeout=30) as r:
                raw=r.read()
                return json.loads(raw) if raw else {}
        except HTTPError as e:
            if e.code==429 and attempt<4:
                delay=int(e.headers.get("Retry-After","5"))
                print(f"Rate limited; waiting {delay}s."); time.sleep(delay); continue
            if e.code in (502,503,504) and method=="GET" and attempt<4:
                time.sleep(2**attempt); continue
            message=e.read().decode(errors="replace")[:500]
            raise RuntimeError(f"HTTP {e.code}: {message}") from None
        except URLError as e:
            if method=="GET" and attempt<4: time.sleep(2**attempt); continue
            raise RuntimeError(f"Network issue: {e.reason}") from None
class Spotify:
    def __init__(self,cfg): 
        self.client=cfg["client_id"]; self.path=DATA/"spotify-token.json"; self.token=read_json(self.path,{})
        if not self.client: raise ValueError("Set client_id in config.json first.")
    def exchange(self,fields):
        data=request(TOKEN,"POST",{"Content-Type":"application/x-www-form-urlencoded"},urlencode({"client_id":self.client,**fields}).encode())
        self.token={**self.token,**data,"expires_at":time.time()+data["expires_in"]-60}
        save_json(self.path,self.token)
    def login(self):
        state=secrets.token_urlsafe(32); verifier=secrets.token_urlsafe(64)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        result={}
        class Handler(BaseHTTPRequestHandler):
            def do_GET(h):
                p=urlparse(h.path)
                if p.path!="/callback":
                    h.send_error(404); return
                q=parse_qs(p.query)
                if q.get("state",[""])[0]!=state:
                    h.send_error(400,"Invalid OAuth state"); return
                result.update({k:v[0] for k,v in q.items()})
                h.send_response(200); h.send_header("Content-Type","text/plain"); h.end_headers()
                h.wfile.write(b"Authorization received. Return to your terminal.")
            def log_message(self,*args): pass
        url="https://accounts.spotify.com/authorize?"+urlencode({"response_type":"code","client_id":self.client,"scope":SCOPES,
            "redirect_uri":REDIRECT,"state":state,"code_challenge_method":"S256","code_challenge":challenge})
        with HTTPServer(("127.0.0.1",8766),Handler) as server:
            server.timeout=1
            print("Open this URL if the browser does not open:\n"+url); webbrowser.open(url)
            end=time.time()+300
            while not result and time.time()<end: server.handle_request()
        if not result.get("code"): raise RuntimeError("Authorization denied or timed out. Run login again.")
        self.token={}
        self.exchange({"grant_type":"authorization_code","code":result["code"],"redirect_uri":REDIRECT,"code_verifier":verifier})
        print("Spotify authorized.")
    def access(self):
        if time.time()<self.token.get("expires_at",0): return self.token["access_token"]
        if not self.token.get("refresh_token"): raise RuntimeError("Run: py bot.py login")
        try: self.exchange({"grant_type":"refresh_token","refresh_token":self.token["refresh_token"]})
        except RuntimeError as e:
            if "invalid_grant" in str(e):
                self.path.unlink(missing_ok=True); self.token={}
                raise RuntimeError("Spotify authorization expired. Run login again.") from None
            raise
        return self.token["access_token"]
    def call(self,path,method="GET",params=None,payload=None):
        url=API+path+("?" + urlencode(params) if params else "")
        body=json.dumps(payload).encode() if payload is not None else None
        return request(url,method,{"Authorization":"Bearer "+self.access(),"Content-Type":"application/json"},body)
    def top(self,period,limit):
        out=[]; offset=0
        while len(out)<limit and offset<200:
            n=min(50,limit-len(out))
            items=self.call("/me/top/tracks",params={"time_range":period,"limit":n,"offset":offset}).get("items",[])
            out.extend(t["uri"] for t in items if URI.fullmatch(t.get("uri","")))
            if len(items)<n or not items: break
            offset+=len(items)
        return list(dict.fromkeys(out))[:limit]
    def match(self,artist,title):
        items=self.call("/search",params={"q":f"track:{title} artist:{artist}","type":"track","limit":5}).get("tracks",{}).get("items",[])
        norm=lambda s: " ".join(s.casefold().split())
        for t in items:
            if norm(t["name"])==norm(title) and any(norm(a["name"])==norm(artist) for a in t["artists"]):
                return t.get("uri","")
        return ""
    def update(self,key,name,uris,description):
        uris=list(dict.fromkeys(u for u in uris if URI.fullmatch(u)))
        if not uris: print(f"Skipping {name}: no matched tracks. Existing playlist left untouched."); return
        if len(uris)>100: raise ValueError("Playlist limit is 100 to permit a single replacement.")
        path=DATA/"playlists.json"; registry=read_json(path,{})
        entry=registry.get(key,{})
        if not entry.get("id"):
            p=self.call("/me/playlists","POST",payload={"name":name,"public":False,"description":description})
            entry={"id":p["id"]}; registry[key]=entry; save_json(path,registry)
        pid=entry["id"]
        # Read current items before write, so manual edits are restored on next update.
        current=[]
        for offset in range(0,101,50):
            data=self.call(f"/playlists/{pid}/items",params={"limit":50,"offset":offset})
            current.extend((row.get("item") or row.get("track") or {}).get("uri","") for row in data.get("items",[]))
            if not data.get("next"): break
        if current==uris: print(f"Unchanged: {name} ({len(uris)})"); return
        self.call(f"/playlists/{pid}/items","PUT",payload={"uris":uris})
        print(f"Updated: {name} ({len(uris)}) https://open.spotify.com/playlist/{pid}")
def pull_listenbrainz(c,cfg,sp):
    user=cfg["listenbrainz_username"]
    if not user: return
    cutoff=int(meta(c,"export_cutoff"))
    since=max(cutoff,int(meta(c,"lb_latest"))-86400,int(time.time())-14*86400)
    cursor=None; batch=[]
    headers={"User-Agent":"NeonMusicPersonalPlaylist/1.0"}
    if cfg.get("listenbrainz_token"): headers["Authorization"]="Token "+cfg["listenbrainz_token"]
    for _ in range(10):
        params={"count":1000}
        if cursor is not None: params["max_ts"]=cursor
        else: params["min_ts"]=since
        result=request("https://api.listenbrainz.org/1/user/"+quote(user,safe="")+"/listens?"+urlencode(params),headers=headers)
        rows=result["payload"]["listens"]
        batch.extend(r for r in rows if int(r["listened_at"])>since)
        if len(rows)<1000 or min(int(r["listened_at"]) for r in rows)<=since: break
        cursor=min(int(r["listened_at"]) for r in rows)
    else: raise RuntimeError("ListenBrainz query too large; narrow history via a fresh export.")
    latest=max((int(r["listened_at"]) for r in batch),default=since)
    before=c.total_changes
    with c:
        for r in batch:
            ts=int(r["listened_at"]); md=r["track_metadata"]; ai=md.get("additional_info",{})
            artist=md.get("artist_name",""); title=md.get("track_name","")
            uri=ai.get("spotify_id") or ai.get("track_uri") or ""
            if uri.startswith("https://open.spotify.com/track/"): uri="spotify:track:"+urlparse(uri).path.split("/")[-1]
            if not URI.fullmatch(uri):
                row=c.execute("SELECT uri FROM matches WHERE artist=? AND title=?",(artist,title)).fetchone()
                uri=row[0] if row else sp.match(artist,title)
                if uri and not row: c.execute("INSERT OR REPLACE INTO matches VALUES(?,?,?)",(artist,title,uri))
            if URI.fullmatch(uri): c.execute("INSERT OR IGNORE INTO plays VALUES(?,?,?,?,?)",(ts,uri,artist,title,"listenbrainz"))
        setmeta(c,"lb_latest",max(int(meta(c,"lb_latest")),latest))
    print(f"ListenBrainz: checked {len(batch)} recent listens; stored {c.total_changes-before-1} new rows (including matches).")
def collect_journal(c,sp):
    """Record actual API-returned events, preserving repeat plays and milliseconds."""
    last=c.execute("SELECT MAX(ts_ms) FROM spotify_journal").fetchone()[0]
    # Start with the most recent page; scan backwards toward a 24h overlap to
    # catch delayed events. Bound pages and validate the descending cursor.
    cutoff=max(0,last-86400000) if last is not None else None
    cursor=None; pages=0; added=0; oldest=None
    while pages<20:
        params={"limit":50}
        if cursor is not None: params["before"]=cursor
        result=sp.call("/me/player/recently-played",params=params)
        items=result.get("items",[])
        if not items: break
        times=[]
        with c:
            for event in items:
                played=event.get("played_at")
                if not played: continue
                dt=datetime.fromisoformat(played.replace("Z","+00:00"))
                ms=int(round(dt.timestamp()*1000)); times.append(ms)
                if cutoff is not None and ms<cutoff: continue
                tr=event.get("track") or {}; uri=tr.get("uri") or ""
                if not URI.fullmatch(uri): continue
                normalized=dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
                artists=", ".join(a.get("name","") for a in tr.get("artists",[]) if a.get("name"))
                cur=c.execute("INSERT OR IGNORE INTO spotify_journal VALUES(?,?,?,?,?,?)",
                    (normalized,ms,uri,artists,tr.get("name") or "",(tr.get("album") or {}).get("name") or ""))
                added+=cur.rowcount
        pages+=1
        if not times: break
        oldest=min(times)
        if cutoff is None or oldest<=cutoff or not result.get("next"): break
        if cursor is not None and oldest>=cursor: break
        cursor=oldest
    if last is not None and oldest is not None and oldest>last:
        print("Journal warning: Spotify's available history did not overlap the previous sync; some listens might be missing.")
    print(f"Spotify journal: recorded {added} new events.")
def export_journal(c,path):
    with Path(path).open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f); writer.writerow(["played_at_utc","spotify_uri","artist","track","album"])
        for r in c.execute("SELECT played_at,uri,artist,title,album FROM spotify_journal ORDER BY ts_ms DESC,uri"):
            # Prevent spreadsheet formula execution for untrusted track metadata.
            writer.writerow([("'" + v) if v.startswith(("=","+","-","@","\t","\r")) else v for v in r])
    print("Journal exported locally. Keep the CSV private.")

def ranking(c,days,limit,now=None):
    threshold=(int(time.time()) if now is None else now)-days*86400 if days else 0
    return c.execute("""SELECT uri,MAX(artist),MAX(title),COUNT(*) AS n,MAX(ts)
         FROM plays WHERE ts>=? GROUP BY uri ORDER BY n DESC,MAX(ts) DESC,uri LIMIT ?""",(threshold,limit)).fetchall()
def validate(cfg):
    keys=set()
    for p in cfg["history_playlists"]+cfg["spotify_top_playlists"]:
        if p["key"] in keys or not 1<=int(p["limit"])<=100: raise ValueError("Playlist keys must be unique; limits must be 1–100.")
        keys.add(p["key"])
        if "days" in p and int(p["days"])<0: raise ValueError("days must be >=0.")
    if cfg["sync_minutes"]<5: raise ValueError("Set sync_minutes to at least 5.")
def sync(c,cfg):
    validate(cfg); sp=Spotify(cfg)
    if cfg.get("spotify_journal"): collect_journal(c,sp)
    pull_listenbrainz(c,cfg,sp)
    for p in cfg["spotify_top_playlists"]:
        sp.update(p["key"],p["name"],sp.top(p["range"],p["limit"]),"Automatically updated using Spotify's own top track rankings.")
    for p in cfg["history_playlists"]:
        results=ranking(c,p["days"],p["limit"])
        sp.update(p["key"],p["name"],[r[0] for r in results],"Personal listening history playlist; updated from imported records and optional ListenBrainz listens.")
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for cmd in ("init","login","preview","sync","watch","disconnect"): sub.add_parser(cmd)
    imp=sub.add_parser("import-history"); imp.add_argument("paths",nargs="+")
    journal=sub.add_parser("export-journal"); journal.add_argument("path",nargs="?",default="listening-journal.csv")
    args=parser.parse_args(); cfg=config()
    if args.command=="init": print(f"Edit {CONFIG}"); return
    if args.command=="login": Spotify(cfg).login(); return
    if args.command=="disconnect":
        answer=input("Delete local token, playlist registry and listening database? Type DELETE: ")
        if answer=="DELETE":
            for f in DATA.glob("*"):
                if f.is_file(): f.unlink()
            cfg["listenbrainz_username"]=""; cfg["listenbrainz_token"]=""; save_json(CONFIG,cfg)
            print("Local data removed. Revoke Spotify app access at https://www.spotify.com/account/apps/ and unlink ListenBrainz there if desired.")
        return
    with db() as c:
        if args.command=="import-history": import_history(c,args.paths,cfg["min_ms_played"])
        elif args.command=="export-journal": export_journal(c,args.path)
        elif args.command=="preview":
            print("Local history:",c.execute("SELECT COUNT(*) FROM plays").fetchone()[0],"plays")
            for p in cfg["history_playlists"]:
                rows=ranking(c,p["days"],p["limit"]); print("\n"+p["name"])
                for i,(_,a,t,n,_) in enumerate(rows[:20],1): print(f"{i:2}. {a} — {t} ({n})")
        elif args.command=="sync": sync(c,cfg)
        elif args.command=="watch":
            while True:
                try: sync(c,cfg)
                except (RuntimeError,ValueError) as e: print("Sync failed:",e,file=sys.stderr)
                print("Next check in",cfg["sync_minutes"],"minutes.",flush=True); time.sleep(cfg["sync_minutes"]*60)
                cfg=config()
if __name__=="__main__":
    try: main()
    except (RuntimeError,ValueError,OSError) as e: sys.exit(f"Error: {e}")
    except KeyboardInterrupt: sys.exit("Stopped.")

