"""Run the whole Sponsight pipeline with one command, like `make`: finished steps are skipped, failed steps are retried.
    python3 code/run_pipeline.py                 run what is out of date
    python3 code/run_pipeline.py --dry-run       show the plan only
    python3 code/run_pipeline.py --force         rerun every step except the live-snapshot ones
    python3 code/run_pipeline.py --only forecast gap_analysis      run just these (and nothing upstream)
    python3 code/run_pipeline.py --refresh       also re-download the job-post snapshot (this changes the data; labels must be redone)
A step is out of date if an output is missing, or an output of one of its dependencies is newer. Logs go to logs/<step>.log."""
import argparse, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline import TASKS, BY_ID, order

def mtime(p): return os.path.getmtime(p) if os.path.exists(p) else None

def stale(t, ran, force):
    if force: return True
    outs = [mtime(o) for o in t.outputs]
    if any(o is None for o in outs): return True
    if any(d in ran for d in t.deps): return True
    newest_in = max([mtime(o) or 0 for d in t.deps for o in BY_ID[d].outputs] or [0])
    return min(outs) < newest_in

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--force", action="store_true"); ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--only", nargs="*"); ap.add_argument("--retries", type=int, default=1)
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); os.chdir(root); os.makedirs("logs", exist_ok=True); os.makedirs("data/.stamps", exist_ok=True)
    ran, rows, failed = set(), [], None
    for t in order():
        if a.only and t.id not in a.only: continue
        if t.refresh_only and not a.refresh and all(mtime(o) for o in t.outputs):
            rows.append((t.id, "kept snapshot", 0)); continue
        if not (a.refresh and t.refresh_only) and not stale(t, ran, a.force):
            rows.append((t.id, "up to date", 0)); continue
        if a.dry_run: rows.append((t.id, "WOULD RUN", 0)); ran.add(t.id); continue
        print(f"\n>>> {t.id}: {t.cmd}", flush=True)
        for attempt in range(a.retries + 1):
            t0 = time.time()
            with open(f"logs/{t.id}.log", "w") as lg: rc = subprocess.run(t.cmd, shell=True, stdout=lg, stderr=subprocess.STDOUT).returncode
            if rc == 0: break
            print(f"    attempt {attempt+1} failed (exit {rc})", flush=True)
            if rc == 2: break                                     # a manual gate: retrying cannot help
        dt = time.time() - t0
        if rc != 0:
            rows.append((t.id, f"FAILED (exit {rc}); see logs/{t.id}.log", dt)); failed = t.id; print(open(f"logs/{t.id}.log").read()[-600:]); break
        for o in t.outputs:
            if o.startswith("data/.stamps/"): open(o, "w").write(time.strftime("%F %T"))
        ran.add(t.id); rows.append((t.id, "done", dt))
    print("\nstep                 result                         seconds")
    for i, r, s in rows: print(f"{i:20s} {r:30s} {s:7.0f}")
    sys.exit(1 if failed else 0)

main()
