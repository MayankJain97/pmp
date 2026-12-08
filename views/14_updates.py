import json

import pandas as pd
import streamlit as st

from pmp.rbac import has_perm
from pmp.services import updates
from pmp.services.content import lessons
from pmp.ui.session import guard, safe
from pmp.ui.theme import hero, note, pill

user = guard("learn.view", "updates")
hero("Updates", "What changed in the syllabus and content, with evidence and approval history")

all_cv = updates.pending()
public = [c for c in all_cv if c["entity"] != "eco_check" and c["status"] in ("approved", "rolled_back")]
st.markdown("#### Published changes")
if public:
    st.dataframe(pd.DataFrame([{"When": c["decided_at"], "What": f"{c['entity']}: {c['ref']}", "Version": c["version"],
                                "Summary": c["summary"], "Status": c["status"]} for c in public]),
                 hide_index=True, width="stretch")
else:
    st.caption("No content changes have been published since launch.")
st.markdown("""
**Latest syllabus news (verified 8 Dec 2026)**
- The PMP exam moved to the **July 2026 Exam Content Outline** on **9 July 2026** (People 33%, Process 41%, Business Environment 26%; 26 tasks).
- PMI revised the outline on **11 August 2026**: tasks and enablers are unchanged; break-placement wording was removed and a training-provider rule was added.
- From **1 December 2026**, live instructor-led training counts toward the 35 hours only from PMI ATPs, China REPs, GAC programs or accredited higher-education institutions (eligibility, not exam content).
""")

if not (has_perm(user.role, "updates.propose") or has_perm(user.role, "updates.approve")):
    st.stop()

st.divider()
st.markdown("### Update Centre (administrators)")
note("Nothing is published until a Super Admin approves it. Every decision is audited and can be rolled back.")

c1, c2 = st.columns(2)
with c1:
    st.markdown("##### Check PMI's official ECO for changes")
    st.caption("Downloads PMI's public ECO PDF and compares its fingerprint with the last check. A change creates a pending review item.")
    if st.button("Run ECO check now", icon=":material/travel_explore:"):
        try:
            r = updates.check_pmi_eco(user)
            if r["previous"] is None:
                st.info(f"Baseline fingerprint recorded ({r['bytes']:,} bytes).")
            elif r["changed"]:
                st.warning("PMI's document has changed. A pending review item was created - compare the new PDF before approving.")
            else:
                st.success("No change since the last check.")
        except Exception as e:
            st.error(f"Could not reach PMI ({type(e).__name__}). Nothing was changed.")
with c2:
    st.markdown("##### Propose a lesson update")
    ls = lessons()
    les = st.selectbox("Lesson", ls, format_func=lambda l: f"{l['task_code']} {l['title']}")
    field = st.selectbox("Field", list(les["body"].keys()))
    cur = les["body"][field]
    new_val = st.text_area("New value (JSON for lists/objects)", json.dumps(cur, indent=1) if not isinstance(cur, str) else cur, height=160)
    summary = st.text_input("What changed and why")
    evidence = st.text_input("Source evidence (URL / document / page)")
    if st.button("Submit for approval", disabled=not (summary and evidence)):
        try:
            val = json.loads(new_val) if not isinstance(cur, str) else new_val
            body = dict(les["body"])
            body[field] = val
            safe(updates.propose, user, "lesson", les["slug"], {"title": les["title"], "body": body}, summary, evidence)
            st.success("Submitted for approval.")
        except json.JSONDecodeError:
            st.error("Invalid JSON.")

st.markdown("##### Review queue and history")
for c in all_cv:
    color = {"pending": "gold", "approved": "teal", "rejected": "red", "rolled_back": "grey"}[c["status"]]
    with st.expander(f"{c['entity']} · {c['ref'][:70]} · v{c['version']} · {c['status']}"):
        st.markdown(pill(c["status"], color), unsafe_allow_html=True)
        st.markdown(f"**Summary:** {c['summary']}  \n**Evidence:** {c['evidence']}")
        if c["affected"]:
            st.markdown(f"**Affected:** {len(c['affected'].get('lessons', []))} lesson(s), {len(c['affected'].get('questions', []))} question(s)")
            st.json(c["affected"], expanded=False)
        a, b = st.columns(2)
        a.markdown("**Previous**")
        a.json(c["previous"], expanded=False)
        b.markdown("**Proposed**")
        b.json(c["proposed"], expanded=False)
        if has_perm(user.role, "updates.approve"):
            if c["status"] == "pending":
                x, y = st.columns(2)
                if x.button("Approve & publish", key=f"ap{c['id']}", type="primary"):
                    safe(updates.decide, user, c["id"], True)
                    st.rerun()
                if y.button("Reject", key=f"rj{c['id']}"):
                    safe(updates.decide, user, c["id"], False)
                    st.rerun()
            if c["status"] == "approved" and c["entity"] in ("lesson", "source"):
                if st.button("Roll back", key=f"rb{c['id']}"):
                    safe(updates.rollback, user, c["id"])
                    st.rerun()
