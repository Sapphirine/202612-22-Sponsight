"""Unified research dashboard and independent assistant at one local endpoint."""
from pathlib import Path
import hashlib
import sys

# Streamlit executes this file as a script and adds its own directory to sys.path.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
from agent_demo.backend import AgentError, backend_label, load_api_key, make_agent
from agent_demo.data_access import DEFAULT_DATA_DIR, DataAccessError
from agent_demo.tools import QueryTools
from agent_demo.dashboard import VIEWS, post_card, render_workspace
from agent_demo.i18n import T, lang

STYLE = """
<style>
:root { color-scheme: light; }
.stApp { background: #F5F7FB; color: #17263D; }
.block-container { max-width: 1580px; padding: 2.1rem 2.4rem 3rem; }
[data-testid="stHeader"] { background: rgba(245,247,251,.94); }
h1, h2, h3 { color: #17263D; letter-spacing: -.025em; }
h1 { font-size: 2rem !important; margin: 0; }
h2 { font-size: 1.65rem !important; }
h3 { font-size: 1.1rem !important; }
p, label, button { font-family: Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
.brand { font-size: 1.4rem; font-weight: 750; letter-spacing: -.05em; color: #17263D; }
.brand-mark { color: #315DCA; }
.eyebrow { color: #66758A; font-size: .8rem; font-weight: 650; letter-spacing: .12em; margin-bottom: .5rem; }
.hero-copy { color: #66758A; font-size: 1rem; max-width: 66ch; line-height: 1.65; }
.snapshot-tag { display: inline-block; background: #EAF0FC; color: #315DCA; border-radius: 7px; padding: .45rem .8rem; font-size: .85rem; font-weight: 600; }
.finding { border-left: 3px solid #315DCA; background: #EDF2FC; border-radius: 0 8px 8px 0; padding: .9rem 1rem; line-height: 1.65; font-size: .95rem; margin: .8rem 0; }
.language-label { font-size: .85rem; font-weight: 650; }
.st-key-assistant_panel { background: #FFFFFF; border: 1px solid #E2E8F2; padding: 1.1rem; border-radius: 14px; position: sticky; top: 1.1rem; }
.st-key-dashboard_panel { background: #FFFFFF; border: 1px solid #E2E8F2; padding: 1.35rem; border-radius: 14px; }
[data-testid="stMetric"] { background: #F7F9FC; border-radius: 9px; padding: .85rem; }
[data-testid="stMetricValue"] { font-size: 1.6rem; font-weight: 650; }
[data-testid="stMetricLabel"] { color: #66758A; font-size: .875rem; }
[data-testid="stChatMessage"] { border-radius: 10px; padding: .85rem; }
[data-testid="stChatInput"] { border-radius: 10px; }
div[data-baseweb="select"] > div, [data-testid="stTextInput"] input { border-radius: 8px; }
button { border-radius: 8px !important; }
hr { border-color: #E8EDF5 !important; }
@media (max-width: 900px) { .block-container { padding: 1.2rem 1rem; } }
</style>
"""


def snapshot_signature():
    """Observe current data/ in place; never redirect or copy a dataset."""
    files = ("company_map.csv", "post_gap.parquet", "gap_results.json", "model_results.json",
             "eval_posts.json", "eval_pairs.json", "q4_wage_levels.json", "wage_levels_monthly.csv")
    result = []
    for name in files:
        try:
            stat = (DEFAULT_DATA_DIR / name).stat()
            result.append((name, stat.st_size, stat.st_mtime_ns))
        except OSError:
            result.append((name, None, None))
    return tuple(result)


def clear_chat():
    """Only the assistant owns these keys. Dashboard selections remain untouched."""
    st.session_state.chat_messages = []
    st.session_state.agent_history = []
    for key in ("last_question", "groq_agent", "credential_signature"):
        st.session_state.pop(key, None)


@st.fragment
def research_panel():
    signature = snapshot_signature()
    if st.session_state.get("dashboard_snapshot_signature") != signature:
        st.session_state.dashboard_tools = QueryTools()
        st.session_state.dashboard_snapshot_signature = signature
    row = st.columns([3, 1])
    with row[0]:
        st.markdown(f'<div class="eyebrow">{T("RESEARCH EXPLORER")}</div>', unsafe_allow_html=True)
    with row[1]:
        if st.button(T("Refresh data"), key="refresh_dashboard", width="stretch"):
            st.session_state.dashboard_tools = QueryTools()
    tools = st.session_state.dashboard_tools
    try:
        scope = tools.store.scope()
        posts = tools.store.posts
        a, b, c = st.columns(3)
        a.metric(T("US job posts"), f"{scope['post_count']:,}")
        b.metric(T("Matched employers"), str(scope["employers_with_us_posts"]))
        c.metric(T("Explicit yes / no statements"), f"{posts.label.isin(['explicit_yes', 'explicit_no']).mean():.1%}")
        st.caption(T("Snapshot: {dates} · H-1B filings FY2022–2026", dates=", ".join(scope["snapshot_dates"])))
        view = st.radio("Research view", VIEWS, horizontal=True, key="research_view", label_visibility="collapsed", format_func=T)
        render_workspace(tools, view)
    except (DataAccessError, OSError) as exc:
        st.error(T("Research data could not be loaded: {err}", err=exc))
        st.caption(T("The assistant remains available independently. Restore the local snapshot and refresh this panel."))


SOURCE_NAMES = {
    "company_map.csv": ("Employer match", "Job-board employer linked to its DOL filing name, hand-checked"),
    "post_gap.parquet": ("Labeled job posts", "What each post says about sponsorship, with the sentence quoted from the original posting"),
    "gap_results.json": ("Say-versus-do analysis", "Job-post wording compared with H-1B filings across 760 employers"),
    "q4_wage_levels.json": ("Wage-level analysis", "Share of wage Levels I to IV in certified filings, FY2022 to 2026"),
    "wage_levels_monthly.csv": ("Monthly wage levels", "Certified filings by month"),
    "eval_posts.json": ("Label check", "Claude's labels against our hand-labeled posts"),
    "eval_pairs.json": ("Match check", "Employer matches against our hand-labeled pairs"),
    "model_results.json": ("Forecast results", "Held-out test of the next-year filing forecast"),
}


def example_posts(store, board, per_label=1):
    """A few real sentences from one employer's own posts, for the Sources panel."""
    posts = store.posts
    posts = posts[posts.board.astype(str).str.casefold().eq(str(board).casefold())]
    rows = []
    for label in ("explicit_yes", "explicit_no"):
        part = posts[posts.label.eq(label) & posts.evidence.fillna("").ne("")]
        if "quote_ok" in part.columns:
            part = part[part.quote_ok.fillna(True).astype(bool)]
        hedged = part.evidence.str.contains(r"\\b(?:not|n't|unable|however|but)\\b", case=False, regex=True)
        part = part.assign(_hedged=hedged, _len=part.evidence.str.len()).sort_values(["_hedged", "_len"])
        for _, row in part.drop_duplicates("evidence").head(per_label).iterrows():
            url = row.get("url")
            rows.append({"label": label, "title": str(row.get("title", "")),
                         "quote": str(row["evidence"])[:260],
                         "url": url if isinstance(url, str) and url.startswith(("https://", "http://")) else None})
    return rows


def render_sources(evidence):
    for scope in evidence["scopes"][:1]:
        st.caption(T("Data: {n:,} US job posts from matched employers, collected {d}. H-1B filings: US Department of Labor LCA disclosure data, FY2022 to 2026.",
                     n=scope.get("post_count", 0), d=", ".join(scope.get("snapshot_dates", []))))
    seen = []
    for src in evidence["sources"]:
        name = str(src.get("file", "")).rsplit("/", 1)[-1]
        if name in seen:
            continue
        seen.append(name)
        title, desc = SOURCE_NAMES.get(name, (name, ""))
        st.markdown(f"**{T(title)}** · {T(desc)}" if desc else f"**{T(title)}**")
    boards = sorted({str(src["board"]) for src in evidence["sources"] if src.get("board")})
    if len(boards) == 1:
        try:
            store = st.session_state.dashboard_tools.store
            examples = example_posts(store, boards[0])
        except Exception:
            examples = []
        if examples:
            st.markdown("**" + T("Sentences from this employer's own job posts") + "**")
            for ex in examples:
                tag = T("Says it sponsors") if ex["label"] == "explicit_yes" else T("Says it does not sponsor")
                link = f" · [{T('View original posting')}]({ex['url']})" if ex["url"] else ""
                st.markdown(f"> {ex['quote']}\n\n{tag} · {ex['title']}{link}")



def render_result(result):
    evidence = result["evidence"]
    if evidence["posts"]:
        with st.expander(T("Job-post evidence ({n})", n=len(evidence["posts"]))):
            for post in evidence["posts"]:
                st.caption(post.get("company", ""))
                post_card(post)
                st.caption(T("Snapshot: {t} · Source: data/post_gap.parquet · ID: {i}", t=post.get("fetched_at", ""), i=post["id"]))
    if evidence["sources"] or evidence["scopes"]:
        with st.expander(T("Sources and data scope")):
            render_sources(evidence)
    if evidence["caveats"]:
        with st.expander(T("Interpretation limits")):
            for caveat in evidence["caveats"]:
                st.write(T(caveat))
    with st.expander(T("Executed queries")):
        for entry in result["trace"]:
            st.write(f"{entry['tool']} — {entry['result']['status']}")
            st.code(entry["arguments"], language="json")
            st.json(entry["result"])


@st.fragment
def assistant_panel():
    if "chat_messages" not in st.session_state:
        clear_chat()
    signature = snapshot_signature()
    if st.session_state.get("chat_snapshot_signature") != signature:
        clear_chat()
        st.session_state.chat_snapshot_signature = signature
    st.markdown(f'<div class="eyebrow">{T("SPONSIGHT ASSISTANT")}</div>', unsafe_allow_html=True)
    st.markdown("### " + T("Ask. Inspect. Understand."))
    st.caption(T("Ask about any employer or the research. Explorer selections do not change this conversation."))
    st.button(T("Clear conversation"), on_click=clear_chat, key="clear_chat")

    # Remove credentials left by sessions using the previous password widget.
    st.session_state.pop("session_groq_key", None)
    try:
        configured_key = load_api_key()
    except AgentError as exc:
        st.info(str(exc))
        st.chat_input(T("Ask about an employer or the analysis"), disabled=True)
        return
    credential_signature = hashlib.sha256(configured_key.encode()).hexdigest()
    if st.session_state.get("credential_signature") != credential_signature:
        st.session_state.pop("groq_agent", None)
        st.session_state.credential_signature = credential_signature

    question = None
    conversation = st.container(height=580, border=False, key="chat_history")
    with conversation:
        if not st.session_state.chat_messages:
            st.markdown(T("**Start with a question**"))
            st.caption(T("Compare job language with filing history, inspect evidence, or ask how the research was evaluated."))
            if lang() == "zh":
                examples = [("查看 Airbnb 的 sponsor 证据", "Airbnb 会 sponsor 吗?请给出证据。"),
                            ("找出帖子和备案对不上的雇主", "哪些雇主的岗位写了不 sponsor,但仍在招新的外国员工(新雇用 LCA)?"),
                            ("了解预测模型", "预测雇主明年是否继续招新的外国员工,这个模型可靠吗?")]
            else:
                examples = [("Check Airbnb's sponsorship evidence", "Does Airbnb sponsor? Show the evidence."),
                            ("Find gaps between posts and filings", "Which employers have posts saying no sponsorship but still file new-employment LCAs?"),
                            ("Understand the forecast", "How reliable is the new-hire filing forecast?")]
            for label, example in examples:
                if st.button(label, width="stretch"):
                    question = example
        else:
            for item in st.session_state.chat_messages:
                with st.chat_message(item["role"]):
                    if item.get("error"):
                        st.error(item["content"])
                    else:
                        st.markdown(item["content"])
                    if item.get("result"):
                        render_result(item["result"])

    if st.session_state.chat_messages and st.session_state.chat_messages[-1].get("error"):
        if st.button(T("Retry last question")):
            question = st.session_state.last_question
    question = st.chat_input(T("Ask about an employer or the analysis"), max_chars=4000) or question
    st.caption(T("Uses local research data · answers include source evidence · model: {m}", m=backend_label()))
    if not question:
        return
    st.session_state.last_question = question
    st.session_state.chat_messages.append({"role": "user", "content": question})
    with conversation:
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            try:
                if "groq_agent" not in st.session_state:
                    st.session_state.groq_agent = make_agent()
                with st.status(T("Checking the dataset..."), expanded=True) as status:
                    asked = question + ("\n\n(请用简体中文回答。)" if lang() == "zh" else "")
                    result = st.session_state.groq_agent.answer(
                        asked, st.session_state.agent_history,
                        on_tool=lambda name: st.write(T("Querying: {name}", name=name)),
                    )
                    status.update(label=T("Answer ready"), state="complete", expanded=False)
                st.session_state.agent_history = result["history"]
                st.session_state.chat_messages.append({"role": "assistant", "content": result["answer"], "result": result})
                st.markdown(result["answer"])
                render_result(result)
            except AgentError as exc:
                st.session_state.chat_messages.append({"role": "assistant", "content": str(exc), "error": True})
                st.rerun()  # Render the error and retry control without another network request.


def main():
    st.set_page_config(page_title="Sponsight | Research & Assistant", layout="wide", initial_sidebar_state="collapsed")
    st.markdown(STYLE, unsafe_allow_html=True)
    if "lang" not in st.session_state:
        st.session_state.lang = "en"
    header, badge = st.columns([3, 1])
    with header:
        st.markdown('<div class="brand"><span class="brand-mark">spon</span>sight</div>', unsafe_allow_html=True)
        st.title(T("Sponsorship, with evidence."))
        st.markdown('<div class="hero-copy">' + T("Explore what job posts say, compare what employers file, and ask the research assistant to explain the evidence.") + '</div>', unsafe_allow_html=True)
    with badge:
        st.markdown('<div class="snapshot-tag">' + T("US EMPLOYER RESEARCH") + '</div>', unsafe_allow_html=True)
        st.caption(T("One workspace. Independent exploration and conversation."))
        choice = st.segmented_control("Language / 语言", ["English", "中文"], default="中文" if lang() == "zh" else "English",
                                      key="lang_choice", label_visibility="collapsed")
        new_lang = "zh" if choice == "中文" else "en"
        if new_lang != st.session_state.lang:
            st.session_state.lang = new_lang
            st.rerun()
    st.write("")
    research, assistant = st.columns([1.8, 1], gap="large")
    with research:
        with st.container(key="dashboard_panel"):
            research_panel()
    with assistant:
        with st.container(key="assistant_panel"):
            assistant_panel()
    st.caption(T("Sponsight · historical research snapshot · An LCA filing is not a visa approval or a promise to sponsor an individual role."))


if __name__ == "__main__":
    main()
