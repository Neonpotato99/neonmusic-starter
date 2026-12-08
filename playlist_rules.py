"""Apply version-1 Neon Music rules to the private starter's encrypted config."""
import argparse
import gzip
import json
import re
from pathlib import Path
from cryptography.fernet import InvalidToken
import cloud


def apply_rules(path):
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict) or document.get("format") != "neon-music-playlist-rules" or document.get("version") != 1:
        raise ValueError("Expected a Neon Music playlist-rules JSON download.")
    discovery = document.get("discovery_playlists", [])
    if not isinstance(discovery, list) or any(not isinstance(rule, dict) or rule.get("enabled", True) is not False for rule in discovery):
        raise ValueError("The public starter does not support discovery playlists. Pause them before applying rules.")
    rules, keys = {}, set()
    for group in ("spotify_top_playlists", "history_playlists"):
        entries = document.get(group)
        if not isinstance(entries, list) or len(entries) > 100:
            raise ValueError("Invalid playlist rule group.")
        rules[group] = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("Invalid playlist rule.")
            key, name, limit = (entry.get(field) for field in ("key", "name", "limit"))
            enabled = entry.get("enabled", True)
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", key) or key in keys:
                raise ValueError("Rule IDs must be unique and contain 1–40 letters, numbers, underscores or hyphens.")
            if not isinstance(name, str) or not name.strip() or len(name) > 100 or type(limit) is not int or not 1 <= limit <= 100 or type(enabled) is not bool:
                raise ValueError("Invalid rule name, size or enabled status.")
            keys.add(key)
            rule = {"key": key, "name": name.strip(), "limit": limit}
            if group == "spotify_top_playlists":
                window = entry.get("range")
                if window not in ("short_term", "medium_term", "long_term"):
                    raise ValueError("Choose a supported Spotify ranking window.")
                rule["range"] = window
            else:
                days = entry.get("days")
                if type(days) is not int or not 0 <= days <= 36500:
                    raise ValueError("Invalid play-count window.")
                rule["days"] = days
            # The starter does not interpret enabled flags. Omit paused rules from
            # the applied configuration; keep the downloaded JSON for later edits.
            if enabled:
                rules[group].append(rule)
    count = sum(map(len, rules.values()))
    if count > 10:
        raise ValueError("Pause rules to stay within 10 active playlists.")
    target = cloud.STATE / "config.enc"
    if not target.is_file():
        raise ValueError("Complete bot setup and download the latest state/config.enc first.")
    cipher = cloud.get_cipher()
    config = json.loads(cloud.unpack(cipher, target))
    if not isinstance(config, dict):
        raise ValueError("Invalid encrypted configuration.")
    config.update(rules)
    cloud.bot.validate({**cloud.bot.DEFAULT, **config})
    temp = target.with_suffix(".enc.tmp")
    temp.write_bytes(cipher.encrypt(gzip.compress(json.dumps(config, ensure_ascii=False, indent=2).encode(), mtime=0)))
    temp.replace(target)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rules", type=Path)
    args = parser.parse_args()
    try:
        count = apply_rules(args.rules)
    except InvalidToken:
        parser.exit(1, "Could not unlock state/config.enc with your Rotation key.\n")
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Saved {count} active playlist rules to state/config.enc.")


if __name__ == "__main__":
    main()
