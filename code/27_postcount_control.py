"""Say-vs-do comparison controlling for how many posts an employer has: employers are cut into 5 equal-size bins by number of US posts;
the difference (active share with a 'no' post minus without) is computed inside each bin and averaged with weights = bin size;
p-value from permuting the has_no label inside each bin (10,000 shuffles)."""
import sys, json, numpy as np, pandas as pd
def strat_test(E, thr, nb=5, B=10000, seed=0):
    d = E.assign(active=E.newh >= thr).copy()
    d["bin"] = pd.qcut(d.n.rank(method="first"), nb, labels=False)
    x = d.active.values.astype(float); h = d.has_no.values.copy(); bins = d.bin.values
    idx = [np.where(bins == k)[0] for k in range(nb)]
    def stat(hh):
        num = den = 0.0
        for ii in idx:
            a, b = hh[ii], ~hh[ii]
            if a.sum() and b.sum():
                w = len(ii); num += w * (x[ii][a].mean() - x[ii][b].mean()); den += w
        return num / den
    obs = stat(h); rng = np.random.default_rng(seed); cnt = 0
    for _ in range(B):
        hh = h.copy()
        for ii in idx: hh[ii] = rng.permutation(h[ii])
        cnt += abs(stat(hh)) >= abs(obs)
    return dict(threshold=thr, weighted_diff=float(obs), p_two_sided=float((cnt + 1) / (B + 1)), n_employers=len(d), n_with_no=int(d.has_no.sum()),
                by_bin=[dict(bin=k, n=int(len(ii)), with_no=int(h[ii].sum()), active_with_no=float(x[ii][h[ii]].mean()) if h[ii].sum() else None,
                             active_without_no=float(x[ii][~h[ii]].mean()) if (~h[ii]).sum() else None) for k, ii in enumerate(idx)])
if __name__ == "__main__":
    E = pd.read_csv(sys.argv[1]); out = {f"active_ge_{t}": strat_test(E, t) for t in (10, 5, 20)}
    for k, v in out.items(): print(k, "diff", round(v["weighted_diff"], 3), "p", round(v["p_two_sided"], 3), "| n", v["n_employers"], "with no", v["n_with_no"])
    json.dump(out, open(sys.argv[2], "w"), indent=1)
