# Neon Music Starter

A personal Spotify playlist automation utility. Use your own private GitHub repository and Spotify developer app. No Neon Music account, hosted database, or paid Neon Music subscription.

**Browser-only listening analysis:** [neonmusic.pages.dev/analyze/](https://neonmusic.pages.dev/analyze/) works without Spotify API access.

## What it does
- Automatically maintains three private playlists: Spotify's top tracks for roughly 4 weeks, 6 months and 1 year.
- Updates the same playlists rather than recreating them each sync.
- Optional: import Spotify Extended Streaming History for separate lifetime, weekly and monthly play-count playlists. These rely on the imported records, not Spotify API-derived metrics.
- Optional: connect ListenBrainz for new plays, after reviewing the service's public-data model.
- Runs on GitHub Actions hourly; your computer does not need to remain on.
- Encrypts configuration, authorization, playlist registry and local history before persisting them in your private repository. The encrypted dashboard can be downloaded and read offline.

## One-time setup

**Requirements:** your own Spotify Premium account (required to own a development-mode app), a GitHub account, Python 3.12, and optionally [Git](https://git-scm.com/downloads) and the [GitHub CLI](https://cli.github.com/). GitHub hosted runners have usage allowances; set a zero spending budget or disable paid usage and monitor billing. The software is free, but it cannot waive Spotify Premium or GitHub billing policies.

1. On the starter repository, select **Use this template → Create a new repository** (if not available, download the code and create a new private repo). Name it e.g. `my-neon-music`. **Choose Private** and do not include any other branches. Never fork the public starter for private state.
2. Log into [Spotify for Developers](https://developer.spotify.com/dashboard). Create a personal development-mode Web API app (or use your existing personal app if you already have one). Add exactly `http://127.0.0.1:8766/callback` as a redirect URI. Copy the **Client ID** only.
3. On your private repository, choose **Code → Download ZIP**, extract it, and double-click `setup-windows.bat`. Follow the prompts and approve Spotify access. On macOS/Linux, use `python3.12 -m pip install --only-binary=:all: -r requirements.txt`, then `python3.12 setup_once.py` in the extracted folder.
4. Copy the contents of your generated `rotation-key.txt` into your **private repository** Settings → Secrets and variables → Actions → New repository secret, named `ROTATION_STATE_KEY`. Keep your own backup of the key in a safe place. Never share it.
5. Upload **only the encrypted files** in `state/` (e.g. `state/config.enc`, `state/auth.enc`) to your private repository, preserving that folder name. Never upload raw config.json, data/, the key, history ZIP/JSON or the entire extracted folder.
6. Go to **Actions → Neon Music playlist sync → Run workflow**. The schedule runs hourly on GitHub's servers. Check the first run, then open Spotify to find your playlists.

### Optional: faster setup using Git and GitHub CLI
After step 1, install Git and GitHub CLI if needed, then run:
```sh
gh auth login
gh repo clone YOUR_GITHUB_USERNAME/my-neon-music
cd my-neon-music
```
Make sure Git commit identity is configured. Run the Windows batch file (or macOS/Linux commands above), then choose automated deployment when prompted. The script verifies your remote is private, belongs to your current GitHub account, checks that no other changes are staged, sets the secret through the CLI without printing it, and commits only the explicitly named encrypted state files after your confirmation. If interrupted after authorization, use `python setup_once.py --deploy` in the private clone to retry where possible; check Git status and existing state before re-running. Never run the installer in this public starter repo.

## Managing existing automation
- Playlist names and lengths are in local config.json. Keep keys stable to avoid duplicate playlists. Bot-managed playlists are overwritten as needed, so don't manually edit them.
- The default uses Spotify's own affinity rankings, not exact play counts. The optional chronological Spotify journal is off by default. No real-time guarantees; GitHub may delay scheduled runs. Spotify tokens may expire and require reauthorization.
- For imports, request Extended Streaming History at [Spotify Privacy](https://www.spotify.com/account/privacy/). Run `python bot.py import-history /path/to/export.zip` then `python bot.py preview`. Import is deduplicated. For ongoing counts optionally add your ListenBrainz username in config; its listening data is public by design, and matches/gaps are best-effort.
- For changes or renewal, disable the scheduled workflow, download the newest encrypted state (not old files), restore it locally with `python cloud.py restore` and your original key, update config or run `python bot.py login`, reseal with `python cloud.py seal`, then upload **only encrypted state** and re-enable. Never replace current state with stale state.
- Download `state/dashboard.html` from your private repository and open it locally. Enter the encryption key locally; no network calls. The dashboard shows up to 10,000 recent records per source, with the full recorded history retained in encrypted SQLite.
- To stop, disable workflow and revoke Spotify app access at https://www.spotify.com/account/apps/. Existing playlists will remain. Remove private repository/database/key if you want to delete stored state; GitHub retention applies.

## Privacy and limitations
Never make a deployed repository public. The public starter contains source code only. Its workflow refuses to execute if its repository is public. This is an independent personal utility, not an official Spotify product. Spotify and GitHub impose platform limits; this is not a way to bypass them. The playlist code does not derive new metrics from Spotify's Web API activity data. Read [Spotify's developer policy](https://developer.spotify.com/policy) and [quota mode](https://developer.spotify.com/documentation/web-api/concepts/quota-modes).

## Tests
`python -m unittest discover -v` runs local tests without real credentials. Actual Spotify authorization and cloud deployment require your own accounts.


## Playlist Rules and hosted profiles

After completing the private bot setup, open [Playlist Rules](https://neonmusic.pages.dev/playlist-rules/) to configure Spotify ranking or imported-history playlists. Download the JSON, then go to **Actions → Neon Music playlist sync → Run workflow** in your private repository. Paste the JSON into `playlist_rules` and run. Keep a copy for later edits, including paused rules. Discovery requires a different bot and must remain paused in this starter. Older copies missing the input can follow the compatibility instructions on that page. History rules require imported or otherwise supported play-count records; if no tracks match, existing playlists are left untouched.

The optional hosted Neon Music account and public profile are separate. This starter does not automatically upload listening history to the hosted site. Spotify Premium and a Personal/development-mode app are required for the private bot.
