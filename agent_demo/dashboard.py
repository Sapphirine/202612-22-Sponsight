"""Research views using the agent's data source, with independent caches and state."""
from __future__ import annotations

import html
import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .data_access import LABELS
from .i18n import T

BLUE = "#315DCA"
INK = "#17263D"
MUTED = "#66758A"
COLORS = {"explicit_yes": "#167B68", "explicit_no": "#BB4355", "auth_required": "#BA8125", "silent": "#A9B7CA"}
NAMES = {"explicit_yes": "Says it sponsors", "explicit_no": "Says it does not sponsor",
         "auth_required": "Requires work authorization", "silent": "Does not mention sponsorship"}
SHORT_NAMES = {"explicit_yes": "Says yes", "explicit_no": "Says no", "auth_required": "Authorization", "silent": "Silent"}
VIEWS = ("Employer", "Overview", "Forecast", "Wage levels", "Validation")


def employer_frame(store):
    """Compute US counts from the post snapshot, never all-location CSV totals."""
    posts = store.posts
    counts = pd.crosstab(posts.board, posts.label).reindex(columns=LABELS, fill_value=0)
    counts["us_posts"] = counts.sum(axis=1)
    frame = store.companies.merge(counts, left_on="board", right_index=True, how="inner")
    return frame.sort_values(["lca_FY2025_26", "company"], ascending=[False, True]).reset_index(drop=True)


def figure_style(fig, height=260, legend=False):
    fig.update_layout(height=height, margin=dict(l=0, r=12, t=15, b=50 if legend else 5),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Arial, sans-serif", size=12, color=INK),
                      showlegend=legend, legend=dict(orientation="h", y=-0.18),
                      hoverlabel=dict(bgcolor="white", font_color=INK))
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(gridcolor="#EDF0F5", zeroline=False)
    return fig


def show(fig, key):
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key=key)


def label_figure(counts):
    total = sum(counts.values())
    fig = go.Figure(go.Bar(
        x=[counts.get(k, 0) for k in LABELS], y=[T(SHORT_NAMES[k]) for k in LABELS], orientation="h",
        marker_color=[COLORS[k] for k in LABELS],
        text=[f"{counts.get(k, 0):,} · {counts.get(k, 0) / max(total, 1):.1%}" for k in LABELS],
        textposition="auto", customdata=[T(NAMES[k]) for k in LABELS],
        hovertemplate=T("%{customdata}<br>%{x:,} posts<extra></extra>"),
    ))
    figure_style(fig, 240)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(title=T("US job posts (count)"), rangemode="tozero")
    return fig


def section_title(title, description):
    st.markdown(f"### {T(title)}")
    st.caption(T(description))


def post_card(post):
    with st.container(border=True):
        label = post.get("label", "silent")
        st.markdown(f'<span class="language-label" style="color:{COLORS.get(label, MUTED)}">'
                    f'{html.escape(T(NAMES.get(label, label)))}</span>', unsafe_allow_html=True)
        st.markdown(f"**{post.get('title', '')}**")
        st.caption(str(post.get("location", "")))
        if post.get("evidence"):
            st.text(post["evidence"])
        else:
            st.caption(T("No sponsorship sentence was captured for this post."))
        if post.get("role_specific"):
            st.caption(T("Scope: this role or program, rather than an employer-wide policy."))
        if post.get("posthoc_fixed"):
            st.caption(T("Label corrected after evaluation."))
        if post.get("quote_ok") is False:
            st.caption(T("Stored quote verification failed; inspect the source before relying on it."))
        if post.get("url"):
            st.link_button(T("View original posting"), post["url"])


def render_employer(tools, frame):
    names = frame.set_index("board").company.to_dict()
    boards = frame.board.tolist()
    default = boards.index("airbnb") if "airbnb" in boards else 0
    board = st.selectbox(T("Choose an employer"), boards, index=default,
                         format_func=lambda b: names[b], key="focus_board")
    profile = tools.get_employer_profile(board)["data"]
    company = profile["company"]
    counts = profile["us_label_counts"]
    st.markdown(f"## {html.escape(company)}")
    st.caption(T("Compare the wording in individual roles with the employer's filing history."))
    m1, m2, m3 = st.columns(3)
    m1.metric(T("US posts checked"), f"{profile['us_posts_in_snapshot']:,}")
    m2.metric(T("LCA filings · FY25–26"), f"{profile['filings_FY2025_26']:,}" if profile["lca_match"] else T("Unknown"))
    m3.metric(T("New-hire LCAs · FY25–26"), f"{profile['new_employment_FY2025_26']:,}" if profile["lca_match"] else T("Unknown"))
    new_hires = profile["new_employment_FY2025_26"] if profile["lca_match"] else None
    if counts["explicit_no"] and new_hires is not None:
        finding = T("{n:,} sampled roles explicitly decline sponsorship, yet the employer filed {h:,} new-employment LCAs (new foreign hires) in FY25–26. Different roles can have different policies.",
                    n=counts["explicit_no"], h=new_hires)
    elif counts["explicit_no"]:
        finding = T("{n:,} sampled roles explicitly decline sponsorship. The employer also has historical filings; different roles can have different policies.", n=counts["explicit_no"])
    else:
        finding = T("No sampled role explicitly declines sponsorship. Silence alone does not establish that an individual role will sponsor.")
    st.markdown(f'<div class="finding">{html.escape(finding)}</div>', unsafe_allow_html=True)
    a, b = st.columns(2, gap="large")
    with a:
        section_title("What the posts say", "Sponsorship language · current US snapshot")
        show(label_figure(counts), "employer_labels")
    with b:
        section_title("What filings show", "Certified H-1B LCAs · fiscal year")
        history = profile["lca_by_fiscal_year"] or {}
        fig = go.Figure(go.Bar(x=[f"FY{y}" for y in history], y=list(history.values()),
                               marker_color=BLUE, text=list(history.values()), textposition="auto",
                               hovertemplate=T("%{x}<br>%{y:,} filings<extra></extra>")))
        figure_style(fig, 240)
        fig.update_yaxes(title=T("LCA filings (count)"))
        show(fig, "employer_filings")
    with st.expander(T("Forecast and employer match")):
        forecast = profile["forecast"]
        probability = forecast["probability_of_new_hire_filing"]
        st.write(T("FY2027 new-hire filing signal:"), forecast["signal"])
        if probability is not None:
            st.write(T("Stored probability of at least one new-employment filing: {p:.1%}", p=probability))
        st.write(T("Matched employer name:"), profile["matched_employer_keys"] or T("Not matched"))
        st.caption(T("New employment only; renewals excluded. This is not the probability that a particular applicant receives sponsorship."))
    st.divider()
    section_title("Explore the evidence", "Filter individual roles and inspect the exact sponsorship sentence.")
    filters = st.columns([1.1, 1.5])
    with filters[0]:
        label = st.selectbox(T("Sponsorship language"), ["all", *LABELS],
                             format_func=lambda x: T("All language") if x == "all" else T(SHORT_NAMES[x]), key="post_label")
    with filters[1]:
        keyword = st.text_input(T("Search roles or locations"), placeholder=T("e.g. engineer, New York"), key="post_keyword")
    posts = tools.store.posts
    posts = posts.loc[posts.board.eq(board)]
    if label != "all":
        posts = posts.loc[posts.label.eq(label)]
    if keyword.strip():
        match = pd.Series(False, index=posts.index)
        for col in ("title", "location", "evidence"):
            match |= posts[col].fillna("").str.contains(keyword.strip(), case=False, regex=False)
        posts = posts.loc[match]
    posts = posts.assign(_order=posts.label.map({"explicit_no": 0, "explicit_yes": 1, "auth_required": 2, "silent": 3}))
    posts = posts.sort_values(["_order", "title", "id"])
    st.caption(T("{n:,} matching roles · counts above cover all {t:,} sampled US roles.", n=len(posts), t=profile['us_posts_in_snapshot']))
    if posts.empty:
        st.info(T("No roles match these filters. Try another label or search term."))
    else:
        pages = list(range(1, math.ceil(len(posts) / 3) + 1))
        filter_signature = (board, label, keyword)
        if st.session_state.get("post_filter_signature") != filter_signature:
            st.session_state.post_page = 1
            st.session_state.post_filter_signature = filter_signature
        page = st.selectbox(T("Evidence page"), pages, key="post_page", format_func=lambda p: T("Page {p} of {n}", p=p, n=len(pages)))
        for post in tools._post_records(posts.iloc[(page - 1) * 3:page * 3]):
            post_card(post)
        st.download_button(T("Download filtered roles"), posts[["title", "location", "label", "evidence", "url"]].to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"{board}_roles.csv", mime="text/csv", key="download_roles")
    st.caption(T("Sources: company_map.csv and post_gap.parquet · matched US positions only."))
    return {"view": "Employer", "board": board, "company": company,
            "filters": {"label": None if label == "all" else label, "keyword": keyword.strip() or None}}


def render_overview(tools, frame):
    posts = tools.store.posts
    gap = tools.store.read_json("gap_results.json")
    section_title("The sponsorship information gap", "What employers say in their posts, alongside their filing behavior.")
    a, b = st.columns([1.1, 1])
    with a:
        show(label_figure(posts.label.value_counts().to_dict()), "overview_labels")
    with b:
        silent = gap["rates"]["silent_but_files"]
        st.metric(T("Silent posts at employers still hiring"), f"{silent['point']:.1%}")
        st.caption(T("95% bootstrap interval: {lo:.1%}–{hi:.1%}", lo=silent["lo"], hi=silent["hi"]))
        no = gap["rates"]["says_no_but_files"]
        st.metric(T("'No sponsorship' posts at employers still hiring"), f"{no['point']:.1%}")
        st.caption(T("Still hiring = at least {t} new-employment LCAs (new foreign hires, renewals excluded) in FY2025–2026. Rates describe this sample.", t=gap["active_threshold"]))
        cmp_ = gap.get("employer_level_comparison")
        if cmp_:
            st.metric(T("Employers with a 'no' post that still file for new hires"), f"{cmp_['active_share_with_no']:.1%}")
            ctl = cmp_["after_controlling_for_number_of_posts"]
            st.caption(T("Employers without a 'no' post: {p:.1%} ({n} employers, {k} with a 'no' post). After accounting for how many posts an employer has, the difference is not reliable (p = {pv:.2f}).",
                         p=cmp_["active_share_without_no"], n=cmp_["n_employers"], k=cmp_["n_with_a_no_post"], pv=ctl["p_two_sided"]))
    st.divider()
    section_title("Compare employers", "Employer-level history does not imply that every role offers sponsorship.")
    gap_only = st.toggle(T("Only employers with a 'does not sponsor' post"), key="gap_only")
    filtered = frame.loc[frame.explicit_no.gt(0)] if gap_only else frame
    dots = frame.loc[frame.explicit_no.gt(0)]
    fig = go.Figure(go.Scatter(x=dots.explicit_no, y=dots.new_FY2025_26,
        mode="markers", marker=dict(size=11, color=BLUE, opacity=.72),
        customdata=dots[["company", "us_posts"]].values,
        hovertemplate=T("<b>%{customdata[0]}</b><br>%{x} posts say no<br>%{y:,} new-hire LCAs · FY25–26<br>%{customdata[1]} US posts<extra></extra>")))
    figure_style(fig, 290)
    fig.update_xaxes(title=T("Posts saying no sponsorship (count)"))
    fig.update_yaxes(title=T("New-hire LCAs · FY2025–2026 (log scale)"), type="log")
    show(fig, "overview_gap")
    table = filtered[["company", "us_posts", "explicit_yes", "explicit_no", "lca_FY2025_26", "new_FY2025_26"]].rename(
        columns={"company": T("Employer"), "us_posts": T("US posts"), "explicit_yes": T("Says yes"), "explicit_no": T("Says no"),
                 "lca_FY2025_26": T("LCAs FY25–26"), "new_FY2025_26": T("New employment")})
    st.dataframe(table, hide_index=True, width="stretch", height=330)
    st.caption(T("{n} employers shown · source: post_gap.parquet, company_map.csv and gap_results.json.", n=len(table)))
    return {"view": "Overview", "filters": {"gap_only": gap_only}}


def render_forecast(tools):
    model = tools.store.read_json("model_results.json")
    section_title("Will an employer keep hiring foreign workers?", "Held-out performance for predicting at least one new-employment H-1B filing (a new foreign hire) in the next fiscal year.")
    keys = ["baseline_filed_last_year", "logistic_regression", "gradient_boosted_trees"]
    labels = [T("New-hire filing last year"), T("Logistic regression"), T("Gradient-boosted trees")]
    rows = [model[k]["test"] for k in keys]
    a, b, c = st.columns(3)
    a.metric(T("Baseline AUC"), f"{rows[0]['auc']:.3f}")
    b.metric(T("Tree model AUC"), f"{rows[2]['auc']:.3f}")
    c.metric(T("AUC improvement"), f"+{rows[2]['auc'] - rows[0]['auc']:.3f}")
    fig = go.Figure(go.Bar(x=[r["auc"] for r in rows], y=labels, orientation="h",
                          marker_color=["#AFBDCF", "#AFBDCF", BLUE],
                          text=[f"{r['auc']:.3f}" for r in rows], textposition="auto"))
    figure_style(fig, 250)
    fig.update_xaxes(title=T("Test AUC (0.5 = chance)"), range=[.5, .85])
    fig.update_yaxes(autorange="reversed", showgrid=False)
    show(fig, "forecast_auc")
    st.markdown("#### " + T("Where the model is weakest"))
    segments = model["segments_test_gbt"]
    fig = go.Figure(go.Bar(x=[T(k) for k in segments], y=[v["auc"] for v in segments.values()],
                          marker_color=BLUE, text=[f"{v['auc']:.2f}" for v in segments.values()], textposition="auto"))
    figure_style(fig, 240)
    fig.update_xaxes(title=T("New-hire filings in the previous year"))
    fig.update_yaxes(title=T("Test AUC"), range=[.4, .9])
    show(fig, "forecast_segments")
    with st.expander(T("Ranking precision and evaluation size")):
        st.dataframe(pd.DataFrame({T("Method"): labels, T("Test employer-years"): [r["n"] for r in rows],
                                   T("Average precision"): [r["ap"] for r in rows],
                                   T("Precision · top 5%"): [r["p_at_top5pct"] for r in rows]}), hide_index=True)
    st.caption(T("Source: model_results.json · filing = new employment only (renewals excluded); this does not predict individual sponsorship or approval."))
    return {"view": "Forecast"}


def render_wages(tools):
    q4 = tools.store.read_json("q4_wage_levels.json")["season_AprJun"]
    section_title("Wage levels over time", "Descriptive changes in certified LCAs. These charts do not establish a policy's causal effect.")
    population = st.selectbox(T("Filing population"), list(q4), index=list(q4).index("new employment only"), key="wage_population", format_func=T)
    group = q4[population]
    years = sorted(group)
    previous, latest = years[-2:]
    a, b, c = st.columns(3)
    a.metric(T("Level I + II · Apr–Jun {y}", y=previous), f"{group[previous]['low_share']:.1%}")
    b.metric(T("Level I + II · Apr–Jun {y}", y=latest), f"{group[latest]['low_share']:.1%}")
    c.metric(T("Change"), f"{(group[latest]['low_share'] - group[previous]['low_share']) * 100:+.1f} pp")
    fig = go.Figure()
    for label, color, values in [
        (T("Level I"), "#C7D4ED", [group[y]["level1"] for y in years]) if all("level1" in group[y] for y in years) else (None, None, None),
        (T("Level II"), "#90A9DB", [group[y]["low_share"] - group[y]["level1"] for y in years]) if all("level1" in group[y] for y in years) else (None, None, None),
        (T("Level III"), "#557ABD", [1 - group[y]["low_share"] - group[y]["level4"] for y in years]) if all("level4" in group[y] for y in years) else (None, None, None),
        (T("Level IV"), "#25477D", [group[y]["level4"] for y in years]) if all("level4" in group[y] for y in years) else (None, None, None),
    ]:
        if label:
            fig.add_trace(go.Bar(x=years, y=[v * 100 for v in values], name=label, marker_color=color,
                                 hovertemplate=f"{label}<br>%{{x}}: %{{y:.1f}}%<extra></extra>"))
    if not fig.data:
        fig.add_trace(go.Bar(x=years, y=[group[y]["low_share"] * 100 for y in years],
                             name=T("Level I + II"), marker_color=BLUE))
    figure_style(fig, 300, legend=True)
    fig.update_layout(barmode="stack")
    fig.update_xaxes(title=T("Fiscal year · April–June"), type="category")
    fig.update_yaxes(title=T("Share of filings (%)"), range=[0, 100])
    show(fig, "wage_levels")
    with st.expander(T("Counts and confidence intervals")):
        st.dataframe(pd.DataFrame([{T("Year"): y, T("Filings"): group[y]["n"], T("Level I + II share"): group[y]["low_share"],
                                   **({T("95% lower"): group[y]["ci"][0], T("95% upper"): group[y]["ci"][1]} if "ci" in group[y] else {})}
                                  for y in years]), hide_index=True)
    monthly = tools.store.table("wage_levels_monthly.csv")
    st.markdown("#### " + T("Monthly context · all certified filings"))
    fig = go.Figure(go.Scatter(x=monthly.ym, y=monthly.low * 100, mode="lines", line=dict(color=BLUE, width=2.5),
                              hovertemplate=T("%{x}<br>Level I + II: %{y:.1f}%<extra></extra>")))
    figure_style(fig, 230)
    fig.update_xaxes(title=T("Calendar month"))
    fig.update_yaxes(title=T("Level I + II share (%)"))
    show(fig, "wage_monthly")
    st.caption(T("Sources: q4_wage_levels.json and wage_levels_monthly.csv · filing populations differ from the matched job-post sample."))
    return {"view": "Wage levels", "population": population}


def render_validation(tools):
    posts = tools.get_evaluation("labeling")["data"]
    pairs = tools.store.read_json("eval_pairs.json")
    section_title("How the evidence was checked", "Human labels, keyword baselines and independently reported evaluation results.")
    a, b, c = st.columns(3)
    a.metric(T("Human-labeled US posts"), str(posts["n_labeled"]))
    b.metric(T("LLM agreement"), f"{posts['llm']['accuracy']:.1%}")
    c.metric(T("Employer-linking F1"), f"{pairs['sys']['f1']:.3f}")
    tab1, tab2 = st.tabs([T("Job-post labels"), T("Employer linking")])
    with tab1:
        fig = go.Figure()
        for name, key, color in [(T("Language model"), "llm", BLUE), (T("Keyword rules"), "rule", "#AFBDCF")]:
            row = posts[key]
            fig.add_trace(go.Bar(x=[T("Accuracy"), T("Cohen's kappa")], y=[row["accuracy"], row["kappa"]],
                                 name=name, marker_color=color, text=[f"{row['accuracy']:.3f}", f"{row['kappa']:.3f}"], textposition="auto"))
        figure_style(fig, 270, legend=True)
        fig.update_layout(barmode="group")
        fig.update_yaxes(title=T("Score (0–1)"), range=[0, 1])
        show(fig, "validation_labels")
        st.markdown("#### " + T("What the human labels say"))
        human = posts["human_label_counts"]
        st.dataframe(pd.DataFrame({T("Human label"): [T(NAMES[k]) for k in LABELS], T("Posts"): [human[k] for k in LABELS]}), hide_index=True)
        st.caption(T("Counts come from the human-label rows of the confusion matrix, not model-prediction counts."))
    with tab2:
        fig = go.Figure()
        for name, key, color in [(T("Name + fuzzy matching"), "sys", BLUE), (T("Exact name only"), "base", "#AFBDCF")]:
            row = pairs[key]
            fig.add_trace(go.Bar(x=[T("Precision"), T("Recall in sample"), T("F1")], y=[row["precision"], row["recall_in_sample"], row["f1"]], name=name, marker_color=color))
        figure_style(fig, 270, legend=True)
        fig.update_layout(barmode="group")
        fig.update_yaxes(title=T("Score (0–1)"), range=[0, 1])
        show(fig, "validation_linking")
        st.caption(T("{n} scored employer pairs. Recall is measured within this sample, not over all employers.", n=pairs["n"]))
    st.caption(T("Two rounds of hand labels (137 posts): 91 posts that preceded 21 post-hoc corrections, and 46 posts drawn afterwards. A third round checked the added employers: 57 posts (stratified, not a random sample) and 40 company matches, of which 37 were the same company. Annotators labeled different rows, so inter-annotator agreement was not measured."))
    st.caption(T("Sources: eval_posts.json and eval_pairs.json. The sample is small and concentrated in technology employers."))
    return {"view": "Validation"}


def render_workspace(tools, view):
    frame = employer_frame(tools.store)
    if frame.empty:
        st.info(T("No matched employers with US posts are available in the current snapshot."))
        return {"view": view}
    if view == "Employer":
        return render_employer(tools, frame)
    if view == "Overview":
        return render_overview(tools, frame)
    if view == "Forecast":
        return render_forecast(tools)
    if view == "Wage levels":
        return render_wages(tools)
    return render_validation(tools)
