"""Round 2 evaluation. Usage: python3 code/17_eval_round2.py <labeled_both.xlsx>
Round 2 posts were drawn after the label corrections were fixed, so they are an untouched test of the final labels.
Also reports round 1 + round 2 pooled (round 1 final labels were corrected after seeing round-1 errors, so use raw LLM there)."""
import sys, json, numpy as np, pandas as pd, openpyxl
from sklearn.metrics import cohen_kappa_score, confusion_matrix
CL = ["explicit_yes","explicit_no","auth_required","silent"]
ws = openpyxl.load_workbook(sys.argv[1])["posts"]
H = pd.DataFrame([{"no":int(r[0]),"human":(r[5] or "").strip(),"h_sentence":r[6],"h_role":(r[7] or "").strip(),"annotator":r[8]}
                  for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None])
K = pd.read_csv("data/label_key_posts_round2.csv")
D = K.merge(H, on=["no","annotator"], how="left")
raw = pd.read_csv("data/labels_llm.csv")[["id","label"]].rename(columns={"label":"llm_raw"})
D = D.merge(raw, on="id", how="left")
print("rows", len(D), "unlabeled", int((D.human.isna() | D.human.eq("")).sum()), "unsure", int((D.human=="unsure").sum()))
G = D[D.human.isin(CL)].copy(); rng = np.random.default_rng(0)
def boot(f,a,b,n=2000):
    idx=np.arange(len(a)); return np.percentile([f(a[s],b[s]) for s in (rng.choice(idx,len(idx)) for _ in range(n))],[2.5,97.5])
out={"n_labeled":int(len(G)),"n_unsure":int((D.human=="unsure").sum())}
for name in ["llm","llm_raw","rule"]:
    a,b=G.human.values,G[name].fillna("silent").values
    acc=(a==b).mean(); kap=cohen_kappa_score(a,b,labels=CL); ca=boot(lambda x,y:(x==y).mean(),a,b)
    print(f"{name:8s} accuracy {acc:.3f} [{ca[0]:.2f},{ca[1]:.2f}] kappa {kap:.3f}  ({int((a==b).sum())}/{len(a)})")
    out[name]={"accuracy":round(acc,3),"acc_ci":[round(x,3) for x in ca],"kappa":round(kap,3)}
cm=pd.DataFrame(confusion_matrix(G.human,G.llm,labels=CL),index=["human:"+c for c in CL],columns=["llm:"+c for c in CL]); print(cm)
print("human label counts:", G.human.value_counts().to_dict())
print("by annotator, llm acc:", G.groupby("annotator").apply(lambda d:(d.human==d.llm).mean()).round(3).to_dict())
U=G[G.kind=="unscreened"]; print("unscreened posts:",len(U),"human non-silent:",int((U.human!="silent").sum()))
Dis=G[G.human!=G.llm][["no","annotator","company","title","human","llm","rule","h_sentence","llm_quote"]]
Dis.to_csv("out/disagreements_posts_round2.csv",index=False); print("disagreements:",len(Dis)); print(Dis[["no","company","human","llm","h_sentence","llm_quote"]].to_string(max_colwidth=70))
E1=G[G.human.isin(["explicit_yes","explicit_no"])&G.llm.isin(["explicit_yes","explicit_no"])].copy()
E1["h"]=E1.h_role.eq("yes"); E1["l"]=E1.llm_role_specific.astype(str).eq("True")
print("role-specific agreement:",len(E1),round(float((E1.h==E1.l).mean()),3) if len(E1) else None)
G.to_csv("data/hand_labels_posts_round2.csv",index=False); json.dump(out,open("data/eval_posts_round2.json","w"),indent=1)
