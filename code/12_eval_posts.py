"""Evaluate rule baseline and LLM labels against the two annotators' blind human labels.
Usage: python3 code/12_eval_posts.py <Nuo_labeled.xlsx> <Yizhi_labeled.xlsx>"""
import sys, json, numpy as np, pandas as pd, openpyxl
from sklearn.metrics import cohen_kappa_score, confusion_matrix
CL = ["explicit_yes","explicit_no","auth_required","silent"]
def load(p, who):
    ws = openpyxl.load_workbook(p)["posts"]
    rows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None]
    return pd.DataFrame([{"no":int(r[0]),"human":(r[5] or "").strip(),"h_sentence":r[6],"h_role":(r[7] or "").strip(),"annotator":who} for r in rows])
H = pd.concat([load(sys.argv[1],"Nuo"), load(sys.argv[2],"Yizhi")])
K = pd.read_csv("data/label_key_posts.csv")
D = K.merge(H, on=["no","annotator"], how="left")
print("rows", len(D), "unlabeled", D.human.eq("").sum() + D.human.isna().sum(), "unsure", (D.human=="unsure").sum())
G = D[D.human.isin(CL)].copy()
rng = np.random.default_rng(0)
def boot(f, a, b, n=2000):
    v=[]; idx=np.arange(len(a))
    for _ in range(n):
        s=rng.choice(idx,len(idx)); v.append(f(a[s],b[s]))
    return np.percentile(v,[2.5,97.5])
out = {"n_labeled": int(len(G)), "n_unsure": int((D.human=="unsure").sum())}
for name in ["llm","rule"]:
    a, b = G.human.values, G[name].values
    acc = (a==b).mean(); kap = cohen_kappa_score(a,b,labels=CL)
    ci_a = boot(lambda x,y:(x==y).mean(), a, b); ci_k = boot(lambda x,y:cohen_kappa_score(x,y,labels=CL), a, b)
    print(f"\n== {name} vs human: accuracy {acc:.3f} [{ci_a[0]:.2f},{ci_a[1]:.2f}]  kappa {kap:.3f} [{ci_k[0]:.2f},{ci_k[1]:.2f}]")
    cm = pd.DataFrame(confusion_matrix(a,b,labels=CL), index=[f"human:{c}" for c in CL], columns=[f"{name}:{c}" for c in CL]); print(cm)
    prec = {}
    for c in CL:
        pred = G[G[name]==c]
        prec[c] = (round(float((pred.human==c).mean()),3), int(len(pred))) if len(pred) else None
    print("precision (of items the labeler called X, share human agrees):", prec)
    out[name] = {"accuracy":round(acc,3),"acc_ci":[round(x,3) for x in ci_a],"kappa":round(kap,3),"kappa_ci":[round(x,3) for x in ci_k],"precision":prec,"confusion":cm.values.tolist()}
    # coarse: does the post make any explicit statement
    ex = lambda s: s.isin(["explicit_yes","explicit_no"])
    print("explicit-vs-not agreement:", round(float((ex(G.human)==ex(G[name])).mean()),3))
print("\nBy annotator, LLM accuracy:", G.groupby("annotator").apply(lambda d:(d.human==d.llm).mean()).round(3).to_dict())
print("Human label distribution by annotator:\n", pd.crosstab(G.annotator, G.human))
U = G[G.kind=="unscreened"]; print("\nUnscreened (no keyword) posts:", len(U), "human non-silent:", int((U.human!="silent").sum()))
print(U[U.human!="silent"][["company","title","human"]].to_string() if (U.human!="silent").any() else "  screen missed none")
# role-specific (column H) for human explicit labels vs LLM role_specific
E_ = G[G.human.isin(["explicit_yes","explicit_no"]) & G.llm.isin(["explicit_yes","explicit_no"])].copy()
E_["h_bool"] = E_.h_role.eq("yes"); E_["l_bool"] = E_.llm_role_specific.astype(str).eq("True")
if len(E_): print("\nrole-specific agreement (both explicit):", len(E_), round(float((E_.h_bool==E_.l_bool).mean()),3), "human yes share", round(float(E_.h_bool.mean()),3), "llm yes share", round(float(E_.l_bool.mean()),3))
out["role_specific"] = {"n":int(len(E_)), "agree": round(float((E_.h_bool==E_.l_bool).mean()),3) if len(E_) else None}
json.dump(out, open("data/eval_posts.json","w"), indent=1)
Dis = G[G.human!=G.llm][["no","annotator","company","title","human","llm","rule","h_sentence","llm_quote"]]
Dis.to_csv("out/disagreements_posts.csv", index=False); print("\ndisagreements (human != llm):", len(Dis))
