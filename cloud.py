"""Encrypt local state for a private GitHub repository; run one cloud sync."""
import argparse, gzip, os, sys
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
import bot
import dashboard

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state"
KEY = ROOT / "rotation-key.txt"
FILES = {
    "config": ROOT / "config.json",
    "auth": ROOT / "data" / "spotify-token.json",
    "playlists": ROOT / "data" / "playlists.json",
    "history": ROOT / "data" / "history.sqlite",
}

def get_state_key(create=False):
    value = os.environ.get("ROTATION_STATE_KEY")
    if not value and KEY.exists():
        value = KEY.read_text(encoding="utf-8").strip()
    if not value and create:
        value = Fernet.generate_key().decode()
        KEY.write_text(value, encoding="utf-8")
        try: KEY.chmod(0o600)
        except OSError: pass
    if not value:
        raise RuntimeError("Missing ROTATION_STATE_KEY. Run cloud.py seal locally or set your repository secret.")
    return value.encode()

def get_cipher(create=False):
    return Fernet(get_state_key(create))

def unpack(cipher, path):
    return gzip.decompress(cipher.decrypt(path.read_bytes()))

def seal(cipher):
    STATE.mkdir(exist_ok=True)
    for name, source in FILES.items():
        target = STATE / (name + ".enc")
        if not source.exists():
            if target.exists():
                target.unlink()
            continue
        raw = source.read_bytes()
        if target.exists() and unpack(cipher, target) == raw:
            continue
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(cipher.encrypt(gzip.compress(raw, mtime=0)))
        tmp.replace(target)

def restore(cipher):
    if not (STATE/"config.enc").exists() or not (STATE/"auth.enc").exists():
        raise RuntimeError("Encrypted configuration or authorization is missing. Set up locally and run cloud.py seal.")
    for name, target in FILES.items():
        source = STATE / (name + ".enc")
        if source.exists():
            raw = unpack(cipher, source)
            target.parent.mkdir(exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(raw)
            try: tmp.chmod(0o600)
            except OSError: pass
            tmp.replace(target)
        elif target.exists():
            target.unlink()

def run():
    cipher = get_cipher()
    restore(cipher)
    try:
        c=bot.db()
        try: bot.sync(c, bot.config())
        finally: c.close()
    finally:
        # Persist token rotation, playlist identity, and any successful DB writes
        # even if a later Spotify operation fails.
        seal(cipher)
        dashboard.render_dashboard(cipher, FILES["history"], FILES["playlists"], STATE/"dashboard.html")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["seal","restore","run"])
    args=parser.parse_args()
    if args.command=="seal":
        if not FILES["config"].exists() or not FILES["auth"].exists():
            raise RuntimeError("Run bot.py init and bot.py login first.")
        seal(get_cipher(create=True))
        print("Encrypted state ready in state/. Your key is in rotation-key.txt. Never commit that key, config.json, or data/.")
    elif args.command=="restore":
        restore(get_cipher())
        print("Encrypted state restored locally.")
    else:
        run()
if __name__=="__main__":
    try: main()
    except InvalidToken:
        sys.exit("Incorrect encryption key or damaged encrypted state. No retry with a different key.")
    except Exception as e:
        # Avoid accidental disclosure of credential-bearing API error bodies.
        if os.getenv("GITHUB_ACTIONS"):
            sys.exit("Cloud sync failed ("+type(e).__name__+"). Check repository setup and Spotify authorization; reauthorize locally if expired.")
        sys.exit(str(e))

