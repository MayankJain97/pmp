import pandas as pd
import streamlit as st
from sqlalchemy import select

from pmp.db import session_scope
from pmp.models import Source
from pmp.rbac import has_perm
from pmp.services import questions as Q
from pmp.ui.session import guard, safe
from pmp.ui.theme import hero, note

user = guard("learn.view", "source_library")
hero("Source Library", "Where every piece of content comes from, its licence and how reliable it is")

CATS = ["Official PMI sources", "Publicly available reference material", "Licensed books", "User-uploaded books",
        "Authorized question banks", "Original AI-generated questions", "Community discussion resources",
        "Other educational resources"]

with session_scope() as s:
    rows = [{c.name: getattr(x, c.name) for c in Source.__table__.columns} for x in s.scalars(select(Source))]
df = pd.DataFrame(rows)

note("Paid or locked sources are listed with their official link only. The portal never bypasses paywalls, DRM, logins or "
     "copyright. Import only material you are authorised to use. No recalled or leaked exam questions are accepted.")

tabs = st.tabs(["All sources"] + (["Import questions"] if has_perm(user.role, "imports.run") else []) +
               (["Add / edit source"] if has_perm(user.role, "sources.manage") else []))
with tabs[0]:
    cat = st.multiselect("Category", CATS)
    view = df[df["category"].isin(cat)] if cat else df
    for c in CATS:
        sub = view[view["category"] == c]
        if sub.empty:
            continue
        st.markdown(f"#### {c} ({len(sub)})")
        st.dataframe(sub[["name", "publisher", "url", "access_type", "licence", "date_checked", "coverage", "reliability",
                          "import_status"]], hide_index=True, width="stretch",
                     column_config={"url": st.column_config.LinkColumn("URL")})

k = 1
if has_perm(user.role, "imports.run"):
    with tabs[k]:
        st.markdown("Upload **CSV**, **JSON** or **JSONL**. Imported questions stay separate from originals (source = imported) "
                    "and start as **draft**.")
        with st.expander("File format"):
            st.code('JSON: {"questions":[{"qid":"IMP-001","stem":"...","options":{"A":"..","B":"..","C":"..","D":".."},'
                    '"correct":["B"],"explanation":"...","why_wrong":{"A":"..."},"task_code":"D1.T2","difficulty":"medium",'
                    '"approach":"agile","topic":"Conflict"}]}\n\nCSV columns: qid,stem,option_a,option_b,option_c,option_d,'
                    'correct (A or A|C),explanation,task_code,difficulty,approach,topic', language=None)
        up = st.file_uploader("Question file", type=["csv", "json", "jsonl"])
        src_name = st.text_input("Source name / attribution", placeholder="e.g., My own notes 2026")
        lic = st.checkbox("I confirm I am authorised to import and use this material (own work or licensed with import rights).")
        if up:
            try:
                rows_in = Q.parse_upload(up.name, up.getvalue())
                res = Q.validate_import(rows_in)
                c1, c2, c3 = st.columns(3)
                c1.metric("Valid", len(res["valid"]))
                c2.metric("Errors", len(res["errors"]))
                c3.metric("Duplicates", len(res["duplicates"]))
                st.markdown("**Preview**")
                st.dataframe(pd.DataFrame(res["valid"])[["qid", "stem", "task_code", "correct"]] if res["valid"] else pd.DataFrame(),
                             hide_index=True, width="stretch")
                if res["errors"]:
                    st.markdown("**Error report**")
                    st.dataframe(pd.DataFrame(res["errors"]), hide_index=True, width="stretch")
                if res["duplicates"]:
                    st.markdown("**Duplicate report**")
                    st.dataframe(pd.DataFrame(res["duplicates"]), hide_index=True, width="stretch")
                if st.button(f"Import {len(res['valid'])} valid question(s) as draft", type="primary",
                             disabled=not (res["valid"] and lic and src_name)):
                    n = safe(Q.commit_import, user, res["valid"], src_name, lic)
                    if n:
                        st.success(f"Import report: {n} imported, {len(res['errors'])} rejected with errors, "
                                   f"{len(res['duplicates'])} skipped as duplicates.")
            except Exception as e:
                st.error(f"Could not read the file: {e}")
    k += 1

if has_perm(user.role, "sources.manage"):
    with tabs[k]:
        with st.form("src"):
            name = st.text_input("Source name")
            c1, c2 = st.columns(2)
            pub = c1.text_input("Publisher")
            url = c2.text_input("Official URL")
            c3, c4, c5 = st.columns(3)
            cat = c3.selectbox("Category", CATS)
            access = c4.selectbox("Access type", ["Free public", "Free public PDF", "Paid", "Paid / free to PMI members",
                                                  "Login required", "Internal"])
            rel = c5.selectbox("Reliability", ["Authoritative", "High", "Secondary", "Anecdotal", "Draft"])
            licence = st.text_input("Licence information")
            cov = st.text_area("Coverage")
            status = st.text_input("Import status", "not imported")
            if st.form_submit_button("Save source", type="primary") and name:
                from datetime import date

                from pmp.services.audit import audit

                with session_scope() as s:
                    src = s.scalar(select(Source).where(Source.name == name)) or Source(name=name, category=cat)
                    src.publisher, src.url, src.category, src.access_type = pub, url, cat, access
                    src.reliability, src.licence, src.coverage, src.import_status = rel, licence, cov, status
                    src.date_checked = date.today()
                    s.add(src)
                    audit(s, user.id, "source.save", name)
                st.success("Saved.")
                st.rerun()
