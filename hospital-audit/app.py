from datetime import date
from urllib.parse import urlparse

import pandas as pd
import streamlit as st

from bidi import isolate_latin
from data_loader import URGENCY_ORDER, load_checklist
from i18n import LANGUAGES, SEVERITY_LABELS, STRINGS
from report import build_report, to_csv_bytes, to_export, to_xlsx_bytes

st.set_page_config(
    page_title="Hospital Cybersecurity Audit Checklist",
    page_icon="🛡️",
    layout="wide",
)

SEVERITY_COLORS = {"High": "red", "Medium": "orange", "Low": "green", "Unrated": "gray"}

# Right-to-left layout and an Arabic font, applied only when Arabic is selected.
# Fonts are set on text elements only (not "*"), so Streamlit's icon font still works.
RTL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700&display=swap');
[data-testid="stMain"], [data-testid="stSidebar"], [data-testid="stPopoverBody"] {
    direction: rtl;
}
[data-testid="stMain"] :is(p, li, h1, h2, h3, h4, label, input, button, summary),
[data-testid="stSidebar"] :is(p, li, h1, h2, h3, label, input, button),
[data-testid="stPopoverBody"] :is(p, li) {
    font-family: 'Cairo', sans-serif;
}
[data-testid="stMarkdownContainer"] { text-align: right; }
[data-testid="stMarkdownContainer"] :is(ol, ul) { padding-right: 1.5em; padding-left: 0; }
/* Reference links are English URLs: keep that list left-to-right. */
[data-testid="stPopoverBody"] ul { direction: ltr; text-align: left; padding-left: 1.5em; padding-right: 0; }
</style>
"""


@st.cache_data
def get_data(lang: str) -> pd.DataFrame:
    return load_checklist(lang)


def esc(text: str) -> str:
    """Stops Streamlit from reading $...$ as maths. In Arabic, also keeps
    English citations (e.g. "9.M.A") in the right order; see bidi.py."""
    text = str(text).replace("$", "\\$")
    return isolate_latin(text) if st.session_state.get("lang") == "ar" else text


def link_label(url: str) -> str:
    p = urlparse(url)
    host = p.netloc.replace("www.", "")
    last = p.path.rstrip("/").split("/")[-1]
    return f"{host} — {last}" if last else host


# --- Progress is kept in session_state ---------------------------------------
# We store completed IDs in our own set (not only in the checkbox widgets),
# because Streamlit forgets a widget's value when the widget is hidden.
if "completed" not in st.session_state:
    st.session_state.completed = set()


def on_toggle(item_id: int, key: str):
    if st.session_state[key]:
        st.session_state.completed.add(item_id)
    else:
        st.session_state.completed.discard(item_id)


def reset_progress():
    st.session_state.completed = set()
    for key in [k for k in st.session_state if k.startswith("chk_")]:
        del st.session_state[key]


# --- Language ---------------------------------------------------------------------
lang = st.sidebar.radio(
    "Language / اللغة", list(LANGUAGES), format_func=LANGUAGES.get, horizontal=True, key="lang"
)
t = STRINGS[lang]


# Streamlit treats a widget whose label changes (English -> Arabic) as a new
# widget and drops its value. So each widget gets a key per language
# ("<name>_en" / "<name>_ar"), its value is remembered under "pref_<name>", and
# a new widget starts from that remembered value.
for other in LANGUAGES:
    if other != lang:
        for k in [k for k in st.session_state if k.endswith(f"_{other}")]:
            del st.session_state[k]


def wkey(name: str, default) -> str:
    """Key for this language's widget, starting from the remembered value."""
    key = f"{name}_{lang}"
    if key not in st.session_state:
        st.session_state[key] = st.session_state.get(f"pref_{name}", default)
    return key


def remember(name: str, value):
    st.session_state[f"pref_{name}"] = value
    return value

if lang == "ar":
    st.markdown(RTL_CSS, unsafe_allow_html=True)

df = get_data(lang)
completed = st.session_state.completed

# Display labels for the English keys used in filters and ranking.
section_names = dict(zip(df["section_key"], df["section"]))
severity_names = SEVERITY_LABELS[lang]
urgency_names = dict(zip(df["urgency"], df["urgency_label"]))

# --- Sidebar filters ------------------------------------------------------------
st.sidebar.header(t["filters"])
hide_done = remember("hide_done", st.sidebar.toggle(t["hide_done"], key=wkey("hide_done", True)))
sel_sections = remember("f_section", st.sidebar.multiselect(
    t["section"], list(section_names), format_func=section_names.get,
    key=wkey("f_section", []), placeholder=t["choose"],
))
sel_severity = remember("f_severity", st.sidebar.multiselect(
    t["severity"], ["High", "Medium", "Low"], format_func=severity_names.get,
    key=wkey("f_severity", []), help=t["severity_help"], placeholder=t["choose"],
))
sel_urgency = remember("f_urgency", st.sidebar.multiselect(
    t["urgency"], URGENCY_ORDER, format_func=lambda u: urgency_names.get(u, u),
    key=wkey("f_urgency", []), help=t["urgency_help"], placeholder=t["choose"],
))
query = remember("f_query", st.sidebar.text_input(
    t["search"], key=wkey("f_query", ""), placeholder=t["search_ph"]
))
st.sidebar.caption(t["filter_note"])
st.sidebar.button(t["reset"], on_click=reset_progress)

# --- Header and progress ----------------------------------------------------------
st.title(f"🛡️ {t['title']}")
st.caption(t["caption"])

total = len(df)
done_n = len(completed)
open_high = int(((df["severity"] == "High") & ~df["id"].isin(completed)).sum())
m1, m2, m3, m4 = st.columns(4)
m1.metric(t["m_total"], total)
m2.metric(t["m_done"], done_n)
m3.metric(t["m_open"], total - done_n)
m4.metric(t["m_open_high"], open_high)
st.progress(done_n / total, text=t["progress"].format(done=done_n, total=total))

tab_check, tab_report, tab_data = st.tabs([t["tab_checklist"], t["tab_report"], t["tab_data"]])

# --- Checklist tab ---------------------------------------------------------------------
with tab_check:
    # --- Apply filters ------------------------------------------------------------------
    mask = pd.Series(True, index=df.index)
    if sel_sections:
        mask &= df["section_key"].isin(sel_sections)
    if sel_severity:
        mask &= df["severity"].isin(sel_severity)
    if sel_urgency:
        mask &= df["urgency"].isin(sel_urgency)
    if query.strip():
        q = query.strip().lower()
        haystack = df.apply(
            lambda r: " ".join([r.title, r.question, r.standard, r.justification, *r.actions]).lower(),
            axis=1,
        )
        mask &= haystack.str.contains(q, regex=False)
    if hide_done:
        mask &= ~df["id"].isin(completed)
    view = df[mask]

    if view.empty:
        if hide_done and done_n == total:
            st.success(t["all_done"])
        else:
            st.info(t["no_match"])

    # --- Items, grouped by section ----------------------------------------------------------
    for section_key, section in section_names.items():
        items = view[view["section_key"] == section_key]
        if items.empty:
            continue
        st.subheader(esc(section))
        for row in items.itertuples():
            with st.container(border=True):
                left, right = st.columns([5, 1], vertical_alignment="center")
                with left:
                    # Hovering the "?" next to the title shows the justification.
                    st.markdown(f"**{row.id}. {esc(row.title)}**", help=esc(row.justification))
                    color = SEVERITY_COLORS.get(row.severity, "gray")
                    st.markdown(
                        f":{color}-badge[{t['badge_severity'].format(label=row.severity_label)}] "
                        f":gray-badge[{t['badge_urgency'].format(label=row.urgency_label)}]"
                    )
                with right:
                    key = f"chk_{row.id}_{lang}"
                    st.session_state.setdefault(key, row.id in completed)
                    st.checkbox(
                        t["done"],
                        key=key,
                        on_change=on_toggle,
                        args=(row.id, key),
                        help=t["done_help"],
                    )

                st.markdown(f"**{t['audit_question']}** {esc(row.question)}")

                with st.popover(f"📚 {t['references']}"):
                    st.markdown(f"**{t['standard']}**")
                    st.markdown(esc(row.standard).replace("\n", "  \n"))
                    st.markdown(f"**{t['links']}**")
                    if row.links:
                        st.markdown("\n".join(f"- [{link_label(url)}]({url})" for url in row.links))
                    else:
                        st.caption(f"⚠️ {t['no_links']}")

                with st.expander(t["details"]):
                    st.markdown(f"**{t['actions']}**")
                    st.markdown("\n".join(f"{i}. {esc(a)}" for i, a in enumerate(row.actions, 1)))
                    st.markdown(f"**{t['justification']}**")
                    st.markdown(esc(row.justification))


# --- Final report tab ---------------------------------------------------------------------
with tab_report:
    st.subheader(t["report_title"])
    st.caption(t["report_caption"])
    order = remember("rank_order", st.radio(
        t["rank_by"],
        ["urgency", "severity"],
        format_func=lambda o: t[f"rank_{o}"],
        horizontal=True,
        key=wkey("rank_order", "urgency"),
    ))
    report = build_report(df, completed, order)

    if report.empty:
        st.success(t["report_empty"])
    else:
        st.markdown(t["report_count"].format(open=len(report), done=len(completed)))

        summary = pd.crosstab(report["urgency"], report["severity"])
        summary = summary.reindex(
            index=[u for u in URGENCY_ORDER if u in summary.index],
            columns=[s for s in ["High", "Medium", "Low"] if s in summary.columns],
        )
        summary = summary.rename(index=urgency_names, columns=severity_names)
        summary.index.name = t["urgency"]
        summary.columns.name = t["severity"]
        st.caption(t["summary_caption"])
        st.dataframe(summary)

        st.dataframe(
            report[["rank", "id", "title", "section", "severity_label", "urgency_label"]].rename(
                columns={"rank": t["col_rank"], "id": t["col_id"], "title": t["col_item"],
                         "section": t["section"], "severity_label": t["severity"],
                         "urgency_label": t["urgency"]}
            ),
            hide_index=True,
            width="stretch",
        )

        export = to_export(report, t)
        stamp = date.today().isoformat()
        d1, d2, _ = st.columns([1, 1, 3])
        d1.download_button(
            t["download_xlsx"], to_xlsx_bytes(export, sheet=t["x_sheet"], rtl=lang == "ar"),
            file_name=f"{t['file_name']}_{stamp}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        d2.download_button(
            t["download_csv"], to_csv_bytes(export),
            file_name=f"{t['file_name']}_{stamp}.csv", mime="text/csv",
        )

        st.markdown(f"#### {t['actions_in_order']}")
        for row in report.itertuples():
            with st.expander(f"#{row.rank} · {row.severity_label} · {row.urgency_label} · {esc(row.title)}"):
                st.caption(f"{esc(row.section)} · {t['item_n'].format(id=row.id)}")
                st.markdown("\n".join(f"{i}. {esc(a)}" for i, a in enumerate(row.actions, 1)))

# --- Data check tab ---------------------------------------------------------------------
with tab_data:
    st.subheader(t["data_title"])
    st.caption(t["data_caption"])
    no_links = df[df["links"].map(len) == 0]
    st.markdown(t["data_no_links"].format(n=len(no_links), ids=", ".join(str(i) for i in no_links["id"])))
    odd_sev = df[df["severity_raw"].str.lower() != df["severity"].str.lower()]
    st.markdown(t["data_odd_sev"])
    st.dataframe(odd_sev[["id", "title", "severity_raw", "severity"]], hide_index=True)
    odd_urg = df[~df["urgency"].isin(URGENCY_ORDER)]
    st.markdown(t["data_odd_urg"].format(values=", ".join(URGENCY_ORDER)))
    st.dataframe(odd_urg[["id", "title", "urgency_raw"]], hide_index=True)
