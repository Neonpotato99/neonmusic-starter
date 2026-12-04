"""One-time Spotify authorization and optionally deploy to your private GitHub clone."""
import json, re, shutil, subprocess, sys
import bot
import cloud

def command(*args, input_text=None):
    result = subprocess.run(args, cwd=cloud.ROOT, text=True, input=input_text,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise RuntimeError(args[0] + " command failed. Check GitHub authentication, repository permissions and network.")
    return result.stdout.strip()

def deploy():
    if not shutil.which("gh") or not shutil.which("git"):
        raise RuntimeError("Install Git and GitHub CLI and clone your private starter repository, or follow the manual instructions.")
    if command("git", "rev-parse", "--show-toplevel") != cloud.ROOT.as_posix().replace("\\","/"):
        # Windows git reports forward-slash paths; compare the resolved paths.
        from pathlib import Path
        if Path(command("git","rev-parse","--show-toplevel")).resolve() != cloud.ROOT:
            raise RuntimeError("Run this inside the root of your private starter clone.")
    origin = command("git","remote","get-url","origin")
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?", origin)
    if not match: raise RuntimeError("Origin must identify your GitHub repository.")
    repo = match.group(1)
    info = json.loads(command("gh","repo","view",repo,"--json","visibility,nameWithOwner,defaultBranchRef"))
    if info["visibility"] != "PRIVATE": raise RuntimeError("Refusing to upload state to a non-private repository.")
    branch = command("git","branch","--show-current")
    if branch != info["defaultBranchRef"]["name"]: raise RuntimeError("Switch to the repository default branch first.")
    if command("git","diff","--cached","--name-only"):
        raise RuntimeError("Unstage existing changes before setting up. No files were uploaded.")
    user = command("gh","api","user","--jq",".login")
    if repo.split("/")[0].casefold() != user.casefold():
        raise RuntimeError("Use a private repository owned by your own GitHub account.")
    paths = ["state/"+n+".enc" for n in cloud.FILES if (cloud.STATE/(n+".enc")).is_file()]
    if not {"state/config.enc","state/auth.enc"}.issubset(paths):
        raise RuntimeError("Encrypted state is incomplete.")
    if input("Upload only encrypted state to " + repo + " (private) and set its Actions secret? Type YES: ").strip() != "YES":
        print("Skipped GitHub deployment."); return
    command("gh","secret","set","ROTATION_STATE_KEY","--repo",repo,input_text=cloud.get_state_key().decode())
    command("git","add","-f","--",*paths)
    command("git","commit","-m","Initialize encrypted Neon Music state")
    command("git","push","origin",branch)
    print("Deployment ready! Visit https://github.com/" + repo + "/actions and run Neon Music playlist sync.")

def main():
    if (cloud.STATE / "auth.enc").exists():
        raise RuntimeError("Encrypted state already exists. Follow reauthorization instructions in README.md rather than replacing state.")
    cfg=bot.config()
    print("Neon Music — one-time Spotify setup")
    print("Create your own Spotify developer app at https://developer.spotify.com/dashboard.")
    print("Set redirect URI exactly: http://127.0.0.1:8766/callback")
    client=input("Spotify Client ID (not Client Secret): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{32}",client):
        raise ValueError("Client ID must be a 32-character alphanumeric string.")
    cfg["client_id"]=client
    bot.save_json(bot.CONFIG,cfg)
    bot.Spotify(cfg).login()
    cloud.seal(cloud.get_cipher(create=True))
    print("\nAuthorization and encryption complete. Your key is in rotation-key.txt; keep it private.")
    print("Manually add ROTATION_STATE_KEY as an Actions secret and upload ONLY state/*.enc to your PRIVATE repo.")
    if shutil.which("gh") and shutil.which("git") and (cloud.ROOT/".git").exists():
        if input("Use installed Git and GitHub CLI to deploy now? [y/N]: ").strip().lower()=="y":
            deploy()
    print("See README.md for the full guide, or run setup_once.py --deploy later.")

if __name__=="__main__":
    try:
        if sys.argv[1:]==["--deploy"]: deploy()
        elif not sys.argv[1:]: main()
        else: sys.exit("Usage: python setup_once.py [--deploy]")
    except (RuntimeError,ValueError,OSError) as e: sys.exit("Setup failed: "+str(e))

