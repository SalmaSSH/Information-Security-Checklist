from datetime import date
from urllib.parse import urlparse

import pandas as pd
import streamlit as st

from data_loader import load_checklist
from report import build_report, to_csv_bytes, to_export, to_xlsx_bytes

st.set_page_config(
    page_title="Hospital Cybersecurity Audit Checklist",
    page_icon="🛡️",
    layout="wide",
)

SEVERITY_COLORS = {"High": "red", "Medium": "orange", "Low": "green", "Unrated": "gray"}


@st.cache_data
def get_data():
    return load_checklist()


def esc(text: str) -> str:
    """Stops Streamlit from reading $...$ as maths."""
    return str(text).replace("$", "\\$")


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


def on_toggle(item_id: int):
    if st.session_state[f"chk_{item_id}"]:
        st.session_state.completed.add(item_id)
    else:
        st.session_state.completed.discard(item_id)


def reset_progress():
    st.session_state.completed = set()
    for key in [k for k in st.session_state if k.startswith("chk_")]:
        del st.session_state[key]


df = get_data()
completed = st.session_state.completed

# --- Sidebar filters ------------------------------------------------------------
st.sidebar.header("Filters")
hide_done = st.sidebar.toggle("Hide completed items", value=True, key="hide_done")
sel_sections = st.sidebar.multiselect(
    "Section", list(dict.fromkeys(df["section"])), key="f_section"
)
sel_severity = st.sidebar.multiselect("Severity", ["High", "Medium", "Low"], key="f_severity")
sel_urgency = st.sidebar.multiselect(
    "Urgency", ["Immediate", "1–4 weeks", "1–3 months", "3–6 months"], key="f_urgency"
)
query = st.sidebar.text_input("Search", key="f_query", placeholder="e.g. backup, MFA, HICP")
st.sidebar.caption("Leave a filter empty to include everything. Filters apply to the Checklist tab only.")
st.sidebar.button("Reset progress", on_click=reset_progress)

# --- Header and progress ----------------------------------------------------------
st.title("🛡️ Hospital Cybersecurity Audit Checklist")
st.caption("BINF 711 · Egyptian hospital · tick an item once the client confirms it is satisfied")

total = len(df)
done_n = len(completed)
open_high = int(((df["severity"] == "High") & ~df["id"].isin(completed)).sum())
m1, m2, m3, m4 = st.columns(4)
m1.metric("Total items", total)
m2.metric("Completed", done_n)
m3.metric("Open", total - done_n)
m4.metric("Open High-severity", open_high)
st.progress(done_n / total, text=f"{done_n} of {total} items completed")

tab_check, tab_report, tab_data = st.tabs(["Checklist", "Final report", "Data check"])

# --- Checklist tab ---------------------------------------------------------------------
with tab_check:
    # --- Apply filters ------------------------------------------------------------------
    mask = pd.Series(True, index=df.index)
    if sel_sections:
        mask &= df["section"].isin(sel_sections)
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
            st.success("Every item is completed 🎉")
        else:
            st.info("No items match the current filters.")

    # --- Items, grouped by section ----------------------------------------------------------
    for section in dict.fromkeys(df["section"]):
        items = view[view["section"] == section]
        if items.empty:
            continue
        st.subheader(section)
        for row in items.itertuples():
            with st.container(border=True):
                left, right = st.columns([5, 1], vertical_alignment="center")
                with left:
                    st.markdown(f"**{row.id}. {esc(row.title)}**")
                    color = SEVERITY_COLORS.get(row.severity, "gray")
                    st.markdown(f":{color}-badge[{row.severity} severity] :gray-badge[Urgency: {row.urgency}]")
                with right:
                    st.checkbox(
                        "Done",
                        value=row.id in completed,
                        key=f"chk_{row.id}",
                        on_change=on_toggle,
                        args=(row.id,),
                    )

                st.markdown(f"**Audit question:** {esc(row.question)}")

                with st.expander("Action items, standards and justification"):
                    st.markdown("**Standard & control**")
                    st.markdown(esc(row.standard).replace("\n", "  \n"))
                    st.markdown("**Associated action items**")
                    st.markdown("\n".join(f"{i}. {esc(a)}" for i, a in enumerate(row.actions, 1)))
                    st.markdown("**Justification**")
                    st.markdown(esc(row.justification))
                    st.markdown("**Reference links**")
                    if row.links:
                        for url in row.links:
                            st.markdown(f"- [{link_label(url)}]({url})")
                    else:
                        st.caption("⚠️ No reference link added yet")


# --- Final report tab ---------------------------------------------------------------------
with tab_report:
    st.subheader("Prioritized list of unresolved items")
    st.caption(
        "Everything not ticked as completed, ranked across all sections. "
        "This is the roadmap to hand to the client at the end of the session."
    )
    order_label = st.radio(
        "Rank by",
        ["Urgency first, then severity", "Severity first, then urgency"],
        horizontal=True,
        key="rank_order",
    )
    order = "urgency" if order_label.startswith("Urgency") else "severity"
    report = build_report(df, completed, order)

    if report.empty:
        st.success("No unresolved items. Everything was confirmed as satisfied. 🎉")
    else:
        st.write(f"**{len(report)} unresolved items** · {len(completed)} confirmed as completed")

        summary = pd.crosstab(report["urgency"], report["severity"])
        summary = summary.reindex(
            index=[u for u in ["Immediate", "1–4 weeks", "1–3 months", "3–6 months"] if u in summary.index],
            columns=[s for s in ["High", "Medium", "Low"] if s in summary.columns],
        )
        st.caption("Unresolved items by urgency and severity")
        st.dataframe(summary)

        st.dataframe(
            report[["rank", "id", "title", "section", "severity", "urgency"]].rename(
                columns={"rank": "Rank", "id": "ID", "title": "Item", "section": "Section",
                         "severity": "Severity", "urgency": "Urgency"}
            ),
            hide_index=True,
            width="stretch",
        )

        export = to_export(report)
        stamp = date.today().isoformat()
        d1, d2, _ = st.columns([1, 1, 3])
        d1.download_button(
            "⬇️ Download Excel", to_xlsx_bytes(export),
            file_name=f"remediation_roadmap_{stamp}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        d2.download_button(
            "⬇️ Download CSV", to_csv_bytes(export),
            file_name=f"remediation_roadmap_{stamp}.csv", mime="text/csv",
        )

        st.markdown("#### Action items, in priority order")
        for row in report.itertuples():
            with st.expander(f"#{row.rank} · {row.severity} · {row.urgency} · {row.title}"):
                st.caption(f"{row.section} · Item {row.id}")
                st.markdown("\n".join(f"{i}. {esc(a)}" for i, a in enumerate(row.actions, 1)))

# --- Data check tab ---------------------------------------------------------------------
with tab_data:
    st.subheader("Data quality check")
    st.caption("Things to fix in the CSV before the grading session.")
    no_links = df[df["links"].map(len) == 0]
    st.write(f"**{len(no_links)} items have no reference link:** "
             + ", ".join(str(i) for i in no_links["id"]))
    odd_sev = df[df["severity_raw"].str.lower() != df["severity"].str.lower()]
    st.write("**Severity values that aren't a single High/Medium/Low:**")
    st.dataframe(odd_sev[["id", "title", "severity_raw", "severity"]], hide_index=True)
    odd_urg = df[df["urgency_raw"].str.contains(r"[;(]| for | to start", regex=True)]
    st.write("**Urgency values with extra wording:**")
    st.dataframe(odd_urg[["id", "title", "urgency_raw", "urgency"]], hide_index=True)
