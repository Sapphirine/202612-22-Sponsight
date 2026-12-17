"""Evaluate company-linking (system vs exact-name baseline) against blind human labels.
Usage: python3 code/13_eval_pairs.py <Nuo_pairs.xlsx> <Yizhi_pairs.xlsx>"""
import sys, json, numpy as np, pandas as pd, openpyxl
def load(p, who):
    ws = openpyxl.load_workbook(p)["pairs"]
    rows = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None]
    return pd.DataFrame([{"company_s":r[0],"employer_s":r[2],"human":(r[6] or "").strip(),"note":r[7],"annotator":who,"pos":i} for i,r in enumerate(rows)])
H = pd.concat([load(sys.argv[1],"Nuo"), load(sys.argv[2],"Yizhi")])
K = pd.read_csv("data/label_key_pairs.csv")
K["pos"] = K.sort_values("no").groupby("annotator").cumcount()
K = K.sort_values(["annotator","no"]); K["pos"] = K.groupby("annotator").cumcount()
D = K.merge(H, on=["annotator","pos"])
bad = D[(D.company.str.strip()!=D.company_s.astype(str).str.strip()) | (D.employer.str.strip()!=D.employer_s.astype(str).str.strip())]
print("rows",len(D),"alignment mismatches",len(bad))
G = D[D.human.isin(["yes","no"])].copy(); G["h"] = G.human.eq("yes")
print("unsure rows:", D[D.human=="unsure"][["company","employer","note"]].to_string())
rng = np.random.default_rng(0)
def prf(pred, h):
    tp=(pred&h).sum(); fp=(pred&~h).sum(); fn=(~pred&h).sum()
    p=tp/(tp+fp) if tp+fp else float("nan"); r=tp/(tp+fn) if tp+fn else float("nan"); f=2*p*r/(p+r) if p+r else float("nan")
    return p,r,f,int(tp),int(fp),int(fn)
out={"n":int(len(G)),"human_yes":int(G.h.sum())}
for name in ["sys","base"]:
    pred=G[name].astype(bool).values; h=G.h.values
    p,r,f,tp,fp,fn=prf(pred,h)
    bs=[]; idx=np.arange(len(G))
    for _ in range(2000):
        s=rng.choice(idx,len(idx)); bs.append(prf(pred[s],h[s])[2])
    ci=np.nanpercentile(bs,[2.5,97.5]); acc=(pred==h).mean()
    print(f"{name}: precision {p:.3f} recall(in-sample) {r:.3f} F1 {f:.3f} [{ci[0]:.2f},{ci[1]:.2f}] acc {acc:.3f}  tp{tp} fp{fp} fn{fn}")
    out[name]={"precision":round(p,3),"recall_in_sample":round(r,3),"f1":round(f,3),"f1_ci":[round(x,3) for x in ci],"tp":tp,"fp":fp,"fn":fn}
S=G[G.sys.astype(bool)]; N=G[~G.sys.astype(bool)]
print("system said match: n",len(S),"human yes",int(S.h.sum()),"| system said no-match: n",len(N),"human yes (missed)",int(N.h.sum()))
print("baseline said match: n",int(G.base.sum()),"human yes",int(G[G.base.astype(bool)].h.sum()),"| human yes not found by baseline:",int((G.h & ~G.base.astype(bool)).sum()))
print("annotator yes share:", G.groupby("annotator").h.mean().round(3).to_dict())
Dis=G[G.sys.astype(bool)!=G.h][["annotator","company","employer","loc","titles","lca_n","sys","base","human","note"]]
print("\nsystem != human:",len(Dis)); print(Dis.to_string(max_colwidth=60))
Dis.to_csv("out/disagreements_pairs.csv",index=False); json.dump(out,open("data/eval_pairs.json","w"),indent=1)
