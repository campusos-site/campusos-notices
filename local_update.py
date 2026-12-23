"""For college websites that time out from GitHub's servers. Run this on your own computer, inside a clone of this repo.

    python3 local_update.py                 updates ramjas and dcac, then pushes
    python3 local_update.py ramjas dcac jdmc

Needs: Python 3.11+, git, and a git login that can push to this repo."""
import os, subprocess, sys

def run(*cmd, check=True):
    return subprocess.run(cmd, check=check).returncode

def main(ids):
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    run("git", "pull", "--rebase", "--autostash")
    failed, files = [], []
    others = [i for i in ids if i != "jdmc"]
    if others and run(sys.executable, "run.py", *others, check=False): failed += others
    if "jdmc" in ids and run(sys.executable, "jdmc.py", check=False): failed.append("jdmc")
    for cid in ids:
        names = [f"data/{cid}.json"] + (["data/jdmc_state.json"] if cid == "jdmc" else [])
        files += [n for n in names if os.path.exists(n)]
    if files: run("git", "add", *files)
    if run("git", "diff", "--cached", "--quiet", check=False):
        run("git", "commit", "-m", "notices: local refresh " + " ".join(ids))
        run("git", "pull", "--rebase", "--autostash")
        run("git", "push")
    else:
        print("nothing new to push")
    print("Read the lines above: any college marked FAILED kept its old notices.")
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["ramjas", "dcac"]))
