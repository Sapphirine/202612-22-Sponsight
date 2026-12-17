"""Keyword-rule baseline for sponsorship language (4 classes) with quoted evidence sentence."""
import pandas as pd
from rule_labels import label, sentences, NO, YES, AUTH  # noqa: F401  (regexes live in rule_labels.py)
if __name__ == "__main__":
    df = pd.read_parquet("data/posts.parquet")
    res = df.text.map(label)
    df["label"] = [r[0] for r in res]; df["evidence"] = [r[1] for r in res]
    df.drop(columns=["text"]).to_parquet("data/post_labels_rule.parquet", index=False)
    print(df.label.value_counts()); print(df.groupby("company").label.value_counts().unstack(fill_value=0).head(70))
    for l in ["explicit_yes","explicit_no"]:
        print("\n##", l)
        for _, r in df[df.label==l].sample(min(8,(df.label==l).sum()), random_state=1).iterrows(): print("-", r.company, "|", r.evidence[:200])
