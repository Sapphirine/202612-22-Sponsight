"""Append the round-3 hand check (results_round3.json) to the pooled evaluation file that 29_pool_eval.py writes."""
import json
r = json.load(open("expand/results_round3.json")); e = json.load(open("app_data/eval_posts.json"))
e["round3_new_employers"] = dict(
    note="Third hand-labeling round on the added employers; posts are stratified by group (not a random sample), so the overall % is not a population estimate. The E-Verify fix was learned from three rows in this sample, so the last Claude figure is not an independent test.",
    posts=dict(n_labeled=r["n_labeled"], n_unsure=r["n_unsure"], claude_raw=r["claude_raw"], claude_after_fixes_1_to_3=r["claude_after_fixes_1_to_3"],
               claude_after_everify_fix=r["claude_after_everify_fix"], keyword_rules=r["keyword_rules"], by_group=r["by_group"], misses=r["misses_after_everify_fix"]),
    company_matches=dict(n=r["pairs"]["n"], same=r["pairs"]["same"], acc=r["pairs"]["acc"],
                         wrong=[w["company"] + " -> " + w["lca_name"] for w in r["pairs"]["wrong"]], removed_from_data=True))
json.dump(e, open("app_data/eval_posts.json", "w"), indent=1); print("round3 added;", e["n_labeled"], "round1+2 posts")
