"""Pool the two rounds of hand labels (91 + 46 = 137 posts) into one eval_posts.json in the same schema the app reads."""
import json, numpy as np, pandas as pd
from sklearn.metrics import cohen_kappa_score
D = "../sponsight/data/"; LABELS = ["explicit_yes", "explicit_no", "auth_required", "silent"]
r1 = pd.read_csv(D + "hand_labels_posts.csv"); r2 = pd.read_csv(D + "hand_labels_posts_round2.csv")
a = pd.DataFrame(dict(h=r1.human_label, llm=r1.llm_label, rule=r1.rule_label, hr=r1.human_role_specific.astype(str), lr=np.nan, rnd=1))
b = pd.DataFrame(dict(h=r2.human, llm=r2.llm, rule=r2.rule, hr=r2.h_role.astype(str), lr=r2.llm_role_specific.map({True: "yes", False: "no"}), rnd=2))
A = pd.concat([a, b], ignore_index=True); A = A[A.h.isin(LABELS)]
rng = np.random.default_rng(0)
def block(col, d):
    y = d.h.values; p = d[col].replace("needs_review", "silent").values; M = pd.crosstab(pd.Categorical(y, LABELS), pd.Categorical(p, LABELS), dropna=False).values
    acc = float((y == p).mean()); kap = float(cohen_kappa_score(y, p, labels=LABELS)); ba, bk = [], []
    for _ in range(2000):
        i = rng.integers(0, len(y), len(y)); ba.append((y[i] == p[i]).mean()); bk.append(cohen_kappa_score(y[i], p[i], labels=LABELS))
    prec = {l: [round(float(M[j, j] / M[:, j].sum()), 3) if M[:, j].sum() else None, int(M[:, j].sum())] for j, l in enumerate(LABELS)}
    return dict(accuracy=round(acc, 3), acc_ci=[round(float(np.percentile(ba, 2.5)), 3), round(float(np.percentile(ba, 97.5)), 3)], kappa=round(kap, 3),
                kappa_ci=[round(float(np.percentile(bk, 2.5)), 3), round(float(np.percentile(bk, 97.5)), 3)], precision=prec, confusion=M.tolist())
r1chk = block("llm", A[A.rnd == 1]); print("round 1 check (expect 0.901, [[13,0,0,0],[0,26,4,1],[0,0,19,0],[0,0,4,24]]):", r1chk["accuracy"], r1chk["confusion"])
out = {"n_labeled": int(len(A)), "n_unsure": int((~pd.concat([a, b]).h.isin(LABELS)).sum()), "rounds": {"round_1": int((A.rnd == 1).sum()), "round_2": int((A.rnd == 2).sum())},
       "llm": block("llm", A), "rule": block("rule", A)}
# role-specific agreement: round 1 reported 36 of 39; round 2 from the labeled rows where the human labeled yes/no and Claude flagged a scope
rs2 = b[b.h.isin(["explicit_yes", "explicit_no"]) & b.hr.isin(["yes", "no"]) & b.lr.isin(["yes", "no"])]
agree2 = int((rs2.hr == rs2.lr).sum()); n2 = len(rs2); print("round-2 role-specific:", agree2, "of", n2)
out["role_specific"] = {"n": 39 + n2, "agree": round((36 + agree2) / (39 + n2), 3)}
out["note"] = "Pooled: round 1 (91 posts, rules tuned on these) + round 2 (46 posts drawn after the rules were fixed, 4 Claude errors). Round-1 and round-2 rows were labeled by different annotators."
json.dump(out, open("app_data/eval_posts.json", "w"), indent=1)
print(json.dumps({k: out[k] for k in ["n_labeled", "rounds", "role_specific"]}), "llm", out["llm"]["accuracy"], out["llm"]["acc_ci"], out["llm"]["kappa"], "rule", out["rule"]["accuracy"], out["rule"]["acc_ci"])
print("confusion llm", out["llm"]["confusion"], "rule", out["rule"]["confusion"])
