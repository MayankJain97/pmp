"""Original diagrams (Graphviz DOT, rendered in the browser by Streamlit)."""
from __future__ import annotations

_STYLE = ('graph [rankdir=LR, bgcolor="transparent", fontname="Inter", pad=0.3, nodesep=0.35, ranksep=0.45];'
          'node [shape=box, style="rounded,filled", fillcolor="#FFFFFF", color="#3157D5", fontname="Inter", '
          'fontcolor="#172033", fontsize=11, margin="0.18,0.08"];'
          'edge [color="#7A88A8", fontname="Inter", fontsize=9, fontcolor="#5B6680"];')


def _dot(body: str, rankdir: str = "LR") -> str:
    return "digraph G {" + _STYLE.replace("rankdir=LR", f"rankdir={rankdir}") + body + "}"


def _chain(nodes: list[str], fill: str = "#E6EDFF") -> str:
    out = "".join(f'n{i} [label="{n}", fillcolor="{fill}"];' for i, n in enumerate(nodes))
    out += "".join(f"n{i} -> n{i + 1};" for i in range(len(nodes) - 1))
    return out


VISUALS = [
    {"key": "predictive", "title": "Predictive project life cycle", "task": "D2.T1",
     "dot": _dot(_chain(["Initiate\n(charter)", "Plan\n(baselines)", "Execute", "Monitor &\nControl", "Close"])
                 + 'n3 -> n2 [label="corrective action", style=dashed];'),
     "explain": "Work flows through phases with detailed up-front planning. Baselines are approved, and monitoring compares actual performance against them; changes go through change control.",
     "terms": ["Baseline", "Phase gate", "Integrated change control"],
     "example": "Building a bridge: design must be complete and approved before construction begins."},
    {"key": "agile", "title": "Agile (Scrum) life cycle", "task": "D2.T1",
     "dot": _dot('pb [label="Product\nbacklog", fillcolor="#E0F6F4"]; sp [label="Sprint\nplanning", fillcolor="#E0F6F4"];'
                 'sb [label="Sprint backlog", fillcolor="#E0F6F4"]; sprint [label="Sprint (1-4 wks)\ndaily stand-up", shape=ellipse, fillcolor="#12A89D", fontcolor="white"];'
                 'inc [label="Increment", fillcolor="#E0F6F4"]; rev [label="Sprint review", fillcolor="#E0F6F4"]; retro [label="Retrospective", fillcolor="#E0F6F4"];'
                 'pb -> sp -> sb -> sprint -> inc -> rev -> retro; rev -> pb [label="feedback", style=dashed]; retro -> sp [label="improve", style=dashed];'),
     "explain": "Work is delivered in short time-boxed iterations. Each sprint produces a usable increment; reviews bring stakeholder feedback into the backlog and retrospectives improve the process.",
     "terms": ["Product owner", "Increment", "Definition of done", "Velocity"],
     "example": "A mobile app team ships a new usable version every two weeks."},
    {"key": "hybrid", "title": "Hybrid project life cycle", "task": "D2.T1",
     "dot": _dot('a [label="Initiate & plan\n(predictive)", fillcolor="#E6EDFF"]; b [label="Iterative build\nsprints 1..n", fillcolor="#E0F6F4"];'
                 'c [label="Regulatory testing\n& approval (predictive)", fillcolor="#E6EDFF"]; d [label="Release &\ntransition", fillcolor="#EFEAFD"];'
                 'a -> b -> c -> d; b -> b [label="iterate"];'),
     "explain": "Combines predictive and adaptive elements, e.g., formal phase gates and approvals around iterative development.",
     "terms": ["Tailoring", "Phase gate", "Iteration"],
     "example": "A medical device: agile software development inside a regulated, gated product life cycle."},
    {"key": "risk", "title": "Risk management flow", "task": "D3.T5",
     "dot": _dot(_chain(["Plan risk\nmanagement", "Identify", "Analyse\n(qual / quant)", "Plan\nresponses", "Implement\nresponses", "Monitor"], "#FDF3DE")
                 + 'n5 -> n1 [label="new risks", style=dashed];'),
     "explain": "Risk management is continuous: new risks are identified while monitoring, and responses are implemented by risk owners when triggers occur.",
     "terms": ["Risk register", "Trigger", "Residual risk", "Secondary risk"],
     "example": "A vendor delay risk is monitored weekly; its trigger (missed prototype date) activates the backup-supplier response."},
    {"key": "change", "title": "Change control process", "task": "D3.T3",
     "dot": _dot('a [label="Change\nrequest"]; b [label="Log in\nchange log"]; c [label="Analyse impact\n(scope, time, cost,\nquality, risk)"];'
                 'd [label="CCB / authority\ndecides", shape=diamond, fillcolor="#FDF3DE"]; e [label="Implement &\nupdate baselines"]; f [label="Communicate\ndecision"];'
                 'a -> b -> c -> d; d -> e [label="approved"]; d -> f [label="rejected"]; e -> f;'),
     "explain": "Every change is logged, analysed and decided by the authorised body; approved changes update baselines and documents, and all decisions are communicated.",
     "terms": ["CCB", "Change log", "Configuration management"],
     "example": "A customer's new report request is estimated at 3 days and approved by the CCB."},
    {"key": "stakeholder", "title": "Power / interest grid", "task": "D1.T4",
     "dot": 'digraph G { graph [bgcolor="transparent"]; node [shape=box, style="filled,rounded", fontname="Inter", fontsize=11, width=2.2, height=0.9];'
            'subgraph cluster0 { label="High power"; style=invis; ks [label="Keep satisfied\n(high power, low interest)", fillcolor="#FDF3DE"]; mc [label="Manage closely\n(high power, high interest)", fillcolor="#FDE8E8"]; }'
            'subgraph cluster1 { label="Low power"; style=invis; mo [label="Monitor\n(low power, low interest)", fillcolor="#EEF1F7"]; ki [label="Keep informed\n(low power, high interest)", fillcolor="#E0F6F4"]; }'
            'ks -> mc [style=invis]; mo -> ki [style=invis]; ks -> mo [style=invis]; {rank=same; ks; mc} {rank=same; mo; ki} }',
     "explain": "Stakeholders are positioned by power and interest to choose an engagement strategy.",
     "terms": ["Stakeholder register", "Engagement assessment matrix"],
     "example": "A powerful, highly interested CFO is managed closely with regular one-to-ones."},
    {"key": "communication", "title": "Communication model", "task": "D1.T8",
     "dot": _dot('s [label="Sender\n(encode)"]; m [label="Message via medium", fillcolor="#E6EDFF"]; r [label="Receiver\n(decode)"]; n [label="Noise", shape=ellipse, fillcolor="#FDE8E8"];'
                 's -> m -> r; n -> m [style=dashed]; r -> s [label="feedback / acknowledge"];'),
     "explain": "Communication succeeds only when the receiver decodes the intended meaning; feedback confirms understanding and noise distorts the message.",
     "terms": ["Push / pull / interactive", "Channels n(n-1)/2"],
     "example": "Following a call with a short written summary confirms agreements across time zones."},
    {"key": "conflict", "title": "Conflict resolution approaches", "task": "D1.T2",
     "dot": _dot('c [label="Conflict", shape=ellipse, fillcolor="#FDE8E8"]; a [label="Collaborate /\nproblem-solve\n(win-win)", fillcolor="#E0F6F4"];'
                 'b [label="Compromise\n(lose-lose)"]; d [label="Smooth /\naccommodate"]; e [label="Force /\ndirect"]; f [label="Withdraw /\navoid"];'
                 'c -> a; c -> b; c -> d; c -> e; c -> f;', "TB"),
     "explain": "Choose the approach by urgency, importance and relationships. Collaboration gives the most durable result.",
     "terms": ["Ground rules", "Team charter"],
     "example": "Two leads disagree on testing; the PM facilitates a problem-solving session."},
    {"key": "team", "title": "Team development (Tuckman)", "task": "D1.T3",
     "dot": _dot(_chain(["Forming", "Storming", "Norming", "Performing", "Adjourning"], "#EFEAFD")),
     "explain": "Teams move through stages; the leader adapts style from directing (forming) to delegating (performing).",
     "terms": ["Situational leadership", "Servant leadership"],
     "example": "A new team argues about tools (storming); agreeing a working agreement moves it to norming."},
    {"key": "governance", "title": "Project governance and escalation", "task": "D3.T1",
     "dot": _dot('sc [label="Steering committee", fillcolor="#EFEAFD"]; sp [label="Sponsor", fillcolor="#EFEAFD"]; pmo [label="PMO"];'
                 'pm [label="Project manager"]; tm [label="Team"]; tm -> pm [label="issues"]; pm -> sp [label="beyond PM threshold"];'
                 'sp -> sc [label="beyond sponsor threshold"]; pmo -> pm [label="standards, support", style=dashed];', "BT"),
     "explain": "Decisions escalate along defined paths when variances exceed thresholds.",
     "terms": ["Escalation threshold", "OPAs"],
     "example": "A 10-day slip exceeds the PM's 5-day threshold and goes to the sponsor."},
    {"key": "scope", "title": "Scope: WBS decomposition", "task": "D2.T2",
     "dot": _dot('p [label="Project", fillcolor="#E6EDFF"]; d1 [label="Deliverable 1"]; d2 [label="Deliverable 2"]; w1 [label="Work package 1.1"];'
                 'w2 [label="Work package 1.2"]; w3 [label="Work package 2.1"]; p -> d1; p -> d2; d1 -> w1; d1 -> w2; d2 -> w3;', "TB"),
     "explain": "The WBS decomposes 100% of the scope into deliverables and work packages; the scope baseline is scope statement + WBS + WBS dictionary.",
     "terms": ["100% rule", "Work package", "WBS dictionary"],
     "example": "Office move: furniture, network, access control and communications as deliverables."},
    {"key": "schedule", "title": "Schedule: critical path", "task": "D2.T8",
     "dot": _dot('s [label="Start", shape=circle]; a [label="A 3d"]; b [label="B 4d"]; c [label="C 7d", color="#D64545", penwidth=2];'
                 'd [label="D 5d", color="#D64545", penwidth=2]; e [label="End", shape=circle]; s -> a [color="#D64545", penwidth=2];'
                 'a -> b; a -> c [color="#D64545", penwidth=2]; b -> d; c -> d [color="#D64545", penwidth=2]; d -> e [color="#D64545", penwidth=2];'),
     "explain": "The critical path (red: A-C-D = 15 days) is the longest path; B has 3 days of float.",
     "terms": ["Float", "Crashing", "Fast tracking"],
     "example": "Delaying C by a day delays the project; delaying B by a day does not."},
    {"key": "cost", "title": "Cost: budget build-up", "task": "D2.T6",
     "dot": _dot('a [label="Activity cost\nestimates"]; b [label="Work package\nestimates"]; c [label="Contingency\nreserve"]; d [label="Cost baseline", fillcolor="#E6EDFF"];'
                 'e [label="Management\nreserve"]; f [label="Project budget", fillcolor="#3157D5", fontcolor="white"]; a -> b -> d; c -> d; d -> f; e -> f;'),
     "explain": "Contingency (known risks) is inside the cost baseline; management reserve (unknown risks) is added on top to form the total budget.",
     "terms": ["BAC", "Contingency reserve", "Management reserve"],
     "example": "Baseline $900k + management reserve $100k = $1M budget."},
    {"key": "quality", "title": "Quality: PDCA and cost of quality", "task": "D2.T7",
     "dot": _dot('p [label="Plan"]; d [label="Do"]; c [label="Check"]; a [label="Act"]; p -> d -> c -> a -> p;'
                 'coq [label="Prevention + appraisal\n< failure costs", shape=note, fillcolor="#FDF3DE"];'),
     "explain": "Continuous improvement cycles; investing in prevention and appraisal is cheaper than paying for failures.",
     "terms": ["Cost of conformance", "Cost of nonconformance", "Control chart"],
     "example": "Adding automated tests (prevention) cut production defects (external failure)."},
    {"key": "procurement", "title": "Procurement and contract types", "task": "D2.T5",
     "dot": _dot('mb [label="Make-or-buy"]; st [label="Strategy &\nSOW"]; bid [label="Bid documents\nRFI / RFQ / RFP"]; sel [label="Source\nselection"];'
                 'neg [label="Negotiate"]; mng [label="Manage contract\n& claims"]; cl [label="Close"]; mb -> st -> bid -> sel -> neg -> mng -> cl;'
                 'fp [label="Fixed price: seller risk", shape=note, fillcolor="#E0F6F4"]; cr [label="Cost-reimbursable: buyer risk", shape=note, fillcolor="#FDE8E8"];'),
     "explain": "Contract type should match scope certainty and the desired risk split.",
     "terms": ["FFP", "CPIF", "T&M", "BATNA"],
     "example": "Well-defined cabling: FFP. Exploratory AI pilot: CPIF."},
    {"key": "benefits", "title": "Benefits realisation", "task": "D2.T3",
     "dot": _dot(_chain(["Business case", "Benefits plan\n(measures, owners)", "Deliver outputs\nincrementally", "Outcomes", "Benefits realised\n(often after closure)"], "#E0F6F4")),
     "explain": "Projects produce outputs; organisations realise benefits when outcomes are adopted. Benefits are measured with owners, often after the project ends.",
     "terms": ["MVP", "Benefit owner", "KPI"],
     "example": "A booking system (output) reduces no-shows (outcome) which saves £200k a year (benefit)."},
    {"key": "orgchange", "title": "Organisational change (ADKAR)", "task": "D3.T7",
     "dot": _dot(_chain(["Awareness", "Desire", "Knowledge", "Ability", "Reinforcement"], "#EFEAFD")),
     "explain": "People move through stages before a change sticks; plan communications, training and reinforcement for each.",
     "terms": ["Change readiness", "Champions"],
     "example": "Field-staff champions build desire for a new expense app before training starts."},
]


def visuals() -> list[dict]:
    return VISUALS
