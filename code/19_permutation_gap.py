"""Is the difference between 'says no' posts and 'silent' posts in the share of employers that still file new-hire LCAs more than chance?
Posts from one employer share one outcome, so we permute at the employer level: shuffle the employers' active/not-active flag among the
matched employers (each employer keeps its own post labels and post counts) and recompute the post-weighted difference."""
import json, numpy as np, pandas as pd
from scipy.stats import fisher_exact
M = pd.read_parquet("data/post_gap.parquet"); M = M[M.geo == "US"].copy()
C = M.groupby("board").agg(active=("active_filer", "first")).astype(bool)
cnt = M.pivot_table(index="board", columns="label", values="id", aggfunc="count", fill_value=0).reindex(C.index).fillna(0)
for c in ["explicit_no", "silent"]:
    if c not in cnt: cnt[c] = 0
no, si = cnt.explicit_no.values.astype(float), cnt.silent.values.astype(float)
def diff(act):
    a = act.astype(float); return (a @ no) / no.sum() - (a @ si) / si.sum()
obs = diff(C.active.values); rng = np.random.default_rng(0); R = 20000
null = np.array([diff(rng.permutation(C.active.values)) for _ in range(R)])
p_one = (np.sum(null >= obs) + 1) / (R + 1); p_two = (np.sum(np.abs(null) >= abs(obs)) + 1) / (R + 1)
has_no = cnt.explicit_no.values > 0; act = C.active.values
tab = [[int((act & has_no).sum()), int((~act & has_no).sum())], [int((act & ~has_no).sum()), int((~act & ~has_no).sum())]]
odds, p_f = fisher_exact(tab)
out = {"posts_no": int(no.sum()), "posts_silent": int(si.sum()), "employers_with_no_post": int(has_no.sum()), "employers": int(len(C)),
       "share_active_no_posts": round(float((C.active.values @ no) / no.sum()), 3), "share_active_silent_posts": round(float((C.active.values @ si) / si.sum()), 3),
       "difference": round(float(obs), 3), "null_95pct_range": [round(float(np.percentile(null, 2.5)), 3), round(float(np.percentile(null, 97.5)), 3)],
       "p_one_sided": round(float(p_one), 4), "p_two_sided": round(float(p_two), 4),
       "employer_level_table [active,inactive] for employers with a 'no' post vs without": tab, "fisher_p_employer_level": round(float(p_f), 3),
       "employers_with_no_post_and_active": f"{tab[0][0]} of {sum(tab[0])}", "employers_without_no_post_and_active": f"{tab[1][0]} of {sum(tab[1])}"}
json.dump(out, open("data/permutation_gap.json", "w"), indent=1); print(json.dumps(out, indent=1))
