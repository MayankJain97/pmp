import streamlit as st

from pmp.services.content import formulas
from pmp.ui.session import guard
from pmp.ui.theme import esc, hero, note, pill

user = guard("learn.view", "formula_lab")
hero("Formula Lab", "Every PMP calculation explained, with worked examples and live calculators")

CALC = {
    "cv": lambda v: v["EV"] - v["AC"], "sv": lambda v: v["EV"] - v["PV"],
    "cpi": lambda v: v["EV"] / v["AC"], "spi": lambda v: v["EV"] / v["PV"],
    "eac_typical": lambda v: v["BAC"] / v["CPI"], "eac_atypical": lambda v: v["AC"] + (v["BAC"] - v["EV"]),
    "eac_both": lambda v: v["AC"] + (v["BAC"] - v["EV"]) / (v["CPI"] * v["SPI"]),
    "etc": lambda v: v["EAC"] - v["AC"], "vac": lambda v: v["BAC"] - v["EAC"],
    "tcpi": lambda v: (v["BAC"] - v["EV"]) / (v["BAC"] - v["AC"]),
    "pert": lambda v: (v["O"] + 4 * v["M"] + v["P"]) / 6, "triangular": lambda v: (v["O"] + v["M"] + v["P"]) / 3,
    "sd": lambda v: (v["P"] - v["O"]) / 6, "float": lambda v: v["LS"] - v["ES"],
    "channels": lambda v: v["n"] * (v["n"] - 1) / 2, "emv": lambda v: v["Probability"] * v["Impact"],
    "bcr": lambda v: v["Benefits"] / v["Costs"], "wsjf": lambda v: v["Cost of Delay"] / v["Job Duration"],
}

fs = formulas()
tab_lab, tab_evm = st.tabs(["All formulas", "EVM all-in-one calculator"])
with tab_lab:
    c1, c2 = st.columns([1, 2.4])
    with c1:
        key = st.radio("Formula", [f["key"] for f in fs], format_func=lambda k: next(f["name"] for f in fs if f["key"] == k))
    f = next(x for x in fs if x["key"] == key)
    with c2:
        st.markdown(f"## {esc(f['name'])}")
        st.markdown(pill(f["task_code"], "blue"), unsafe_allow_html=True)
        st.code(f["expr"], language=None)
        st.markdown("**Variables**")
        for k, v in f["vars"].items():
            st.markdown(f"- **{k}** - {v}")
        st.markdown(f"**When to use it.** {f['when']}")
        st.markdown(f"**Worked example.** {f['example']}")
        st.markdown("**Calculator**")
        cols = st.columns(len(f["inputs"]))
        vals = {}
        for col, name in zip(cols, f["inputs"]):
            default = 0.3 if name == "Probability" else 1.0
            vals[name] = col.number_input(name, value=default, key=f"{key}_{name}", format="%.4f" if name in {"CPI", "SPI", "Probability"} else "%.2f")
        try:
            res = CALC[key](vals)
            st.success(f"Result: **{res:,.4g}**")
        except ZeroDivisionError:
            st.error("Division by zero - check your inputs.")
        with st.expander("Practice question"):
            st.markdown(f["practice"])
            if st.toggle("Show answer", key=f"pa_{key}"):
                st.success(f["practice_answer"])
        st.markdown("**Common calculation mistakes**")
        for m in f["mistakes"]:
            st.markdown(f"- {m}")

with tab_evm:
    c = st.columns(4)
    bac = c[0].number_input("BAC", value=200000.0, step=1000.0)
    pv = c[1].number_input("PV", value=80000.0, step=1000.0)
    ev = c[2].number_input("EV", value=70000.0, step=1000.0)
    ac = c[3].number_input("AC", value=90000.0, step=1000.0)
    if ac and pv:
        cpi, spi = ev / ac, ev / pv
        eac = bac / cpi
        r = st.columns(4)
        r[0].metric("CV", f"{ev - ac:,.0f}", "over budget" if ev < ac else "under budget", delta_color="off")
        r[1].metric("SV", f"{ev - pv:,.0f}", "behind" if ev < pv else "ahead", delta_color="off")
        r[2].metric("CPI", f"{cpi:.3f}")
        r[3].metric("SPI", f"{spi:.3f}")
        r = st.columns(4)
        r[0].metric("EAC (BAC/CPI)", f"{eac:,.0f}")
        r[1].metric("ETC", f"{eac - ac:,.0f}")
        r[2].metric("VAC", f"{bac - eac:,.0f}")
        r[3].metric("TCPI (to BAC)", f"{(bac - ev) / (bac - ac):.3f}" if bac != ac else "n/a")
        note("Interpretation: index below 1.0 is unfavourable; above 1.0 is favourable. Variance below 0 is unfavourable.")
