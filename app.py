import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import uuid
import json

st.set_page_config(page_title="Personal AI OS Planner", layout="wide")

# -----------------------------
# Helpers
# -----------------------------
def safe_float(x, default=0.0):
    try:
        return float(x)
    except Exception:
        return default

def days_until(deadline: datetime) -> float:
    delta = deadline - datetime.now()
    return max(delta.total_seconds() / 86400.0, 0.0)

def urgency_from_days(d: float) -> float:
    # 0-10 scale, more urgent when fewer days left
    if d <= 1:
        return 10
    if d <= 3:
        return 8
    if d <= 7:
        return 6
    if d <= 14:
        return 4
    return 2

def priority_score(urgency, impact, deadline_confidence):
    # Base model requested: urgency × impact × deadline confidence
    return round(urgency * impact * deadline_confidence, 2)

def make_id():
    return str(uuid.uuid4())[:8]

def append_audit(logs, event_type, message, actor="system", payload=None):
    logs.append({
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "event_type": event_type,
        "actor": actor,
        "message": message,
        "payload": payload or {}
    })

# -----------------------------
# Session state init
# -----------------------------
if "emails" not in st.session_state:
    st.session_state.emails = []
if "calendar_events" not in st.session_state:
    st.session_state.calendar_events = []
if "tasks" not in st.session_state:
    st.session_state.tasks = []
if "actions_queue" not in st.session_state:
    st.session_state.actions_queue = []
if "memory_vectors" not in st.session_state:
    st.session_state.memory_vectors = []  # simulated vector DB
if "memory_relational" not in st.session_state:
    st.session_state.memory_relational = []  # simulated relational DB rows
if "audit_logs" not in st.session_state:
    st.session_state.audit_logs = []

# Seed demo data once
if "seeded" not in st.session_state:
    seed_emails = [
        {
            "id": make_id(),
            "source": "Gmail",
            "sender": "manager@company.com",
            "subject": "Need Q3 roadmap by Friday",
            "body": "Please share an updated roadmap by Friday EOD.",
            "deadline": (datetime.now() + timedelta(days=3)).isoformat(),
            "impact": 9.0,
            "deadline_confidence": 0.9,
        },
        {
            "id": make_id(),
            "source": "Outlook",
            "sender": "hr@company.com",
            "subject": "Benefits enrollment reminder",
            "body": "Complete your enrollment by next week.",
            "deadline": (datetime.now() + timedelta(days=8)).isoformat(),
            "impact": 5.0,
            "deadline_confidence": 0.8,
        },
    ]
    st.session_state.emails.extend(seed_emails)

    seed_calendar = [
        {
            "id": make_id(),
            "title": "Team Sync",
            "start": (datetime.now() + timedelta(days=1, hours=2)).isoformat(),
            "end": (datetime.now() + timedelta(days=1, hours=3)).isoformat(),
            "attendees": ["you@company.com", "team@company.com"],
        },
        {
            "id": make_id(),
            "title": "1:1 Manager",
            "start": (datetime.now() + timedelta(days=1, hours=2, minutes=30)).isoformat(),
            "end": (datetime.now() + timedelta(days=1, hours=3, minutes=0)).isoformat(),
            "attendees": ["you@company.com", "manager@company.com"],
        },
    ]
    st.session_state.calendar_events.extend(seed_calendar)
    st.session_state.seeded = True
    append_audit(st.session_state.audit_logs, "seed_data", "Seeded demo emails and calendar events")

# -----------------------------
# Core simulation functions
# -----------------------------
def triage_inbox_and_extract_tasks():
    created = 0
    for mail in st.session_state.emails:
        # simple "task extraction" heuristic
        if any(keyword in (mail["subject"] + " " + mail["body"]).lower()
               for keyword in ["need", "please", "reminder", "complete", "share", "by"]):
            deadline_dt = datetime.fromisoformat(mail["deadline"])
            d_left = days_until(deadline_dt)
            urgency = urgency_from_days(d_left)
            impact = safe_float(mail["impact"], 5.0)
            conf = safe_float(mail["deadline_confidence"], 0.8)
            score = priority_score(urgency, impact, conf)

            task = {
                "id": make_id(),
                "origin_email_id": mail["id"],
                "title": mail["subject"],
                "description": mail["body"],
                "deadline": mail["deadline"],
                "urgency": urgency,
                "impact": impact,
                "deadline_confidence": conf,
                "priority_score": score,
                "status": "open",
                "explainability": {
                    "formula": "urgency × impact × deadline_confidence",
                    "inputs": {
                        "urgency": urgency,
                        "impact": impact,
                        "deadline_confidence": conf
                    },
                    "reasoning": f"Derived urgency from {round(d_left,2)} days until deadline."
                }
            }

            if not any(t["origin_email_id"] == task["origin_email_id"] for t in st.session_state.tasks):
                st.session_state.tasks.append(task)
                created += 1
                append_audit(
                    st.session_state.audit_logs,
                    "task_extracted",
                    f"Task '{task['title']}' extracted from inbox",
                    payload={"task_id": task["id"], "priority_score": score}
                )

                # "Memory layer" write (simulated)
                st.session_state.memory_relational.append({
                    "entity_type": "task",
                    "entity_id": task["id"],
                    "title": task["title"],
                    "deadline": task["deadline"],
                    "priority_score": task["priority_score"]
                })
                st.session_state.memory_vectors.append({
                    "entity_id": task["id"],
                    "text": f"{task['title']} {task['description']}",
                    "embedding": list(np.random.rand(8))  # fake embedding vector
                })

    return created

def detect_calendar_conflicts():
    events = st.session_state.calendar_events
    conflicts = []
    for i in range(len(events)):
        for j in range(i + 1, len(events)):
            a = events[i]
            b = events[j]
            a_start = datetime.fromisoformat(a["start"])
            a_end = datetime.fromisoformat(a["end"])
            b_start = datetime.fromisoformat(b["start"])
            b_end = datetime.fromisoformat(b["end"])
            overlap = max(a_start, b_start) < min(a_end, b_end)
            if overlap:
                conflicts.append((a, b))
    return conflicts

def propose_agent_actions():
    st.session_state.actions_queue = []
    # Task-based actions
    for t in sorted(st.session_state.tasks, key=lambda x: x["priority_score"], reverse=True):
        if t["status"] == "open" and t["priority_score"] >= 40:
            st.session_state.actions_queue.append({
                "action_id": make_id(),
                "action_type": "draft_response",
                "target": t["id"],
                "proposal": f"Draft reply for high-priority task '{t['title']}'",
                "requires_human_approval": True,
                "status": "pending_approval"
            })
    # Calendar conflict actions
    conflicts = detect_calendar_conflicts()
    for a, b in conflicts:
        st.session_state.actions_queue.append({
            "action_id": make_id(),
            "action_type": "calendar_reschedule_proposal",
            "target": f"{a['id']}|{b['id']}",
            "proposal": f"Propose rescheduling '{b['title']}' by +30 minutes to resolve overlap with '{a['title']}'",
            "requires_human_approval": True,
            "status": "pending_approval"
        })
    append_audit(
        st.session_state.audit_logs,
        "actions_generated",
        f"Generated {len(st.session_state.actions_queue)} agent action proposals",
        payload={"count": len(st.session_state.actions_queue)}
    )

# -----------------------------
# UI
# -----------------------------
st.title("🧠 Personal AI OS (Prototype Planner)")
st.caption("Streamlit demo: inbox triage, task extraction, priority scoring, approvals, memory, explainability, audit logs.")

tabs = st.tabs([
    "1) Architecture",
    "2) Data Model (DB Schema)",
    "3) API Contracts",
    "4) Milestones",
    "5) Live Prototype"
])

with tabs[0]:
    st.subheader("Proposed Architecture (Full-Stack + Microservices)")
    st.markdown("""
**Frontend**
- React dashboard for inbox triage, calendar view, approvals, decision logs

**Backend Services (Node/Python)**
- **Ingestion Service**: Gmail/Outlook + Calendar sync
- **Task Intelligence Service**: extraction + priority scoring model
- **Agent Orchestrator**: proposes actions, enforces human approval workflow
- **Memory Service**: vector retrieval + relational records
- **Audit Service**: explainability + immutable decision/audit trail
- **API Gateway**: unified client interface + auth/rate limiting

**Data Layer**
- **Postgres**: users, messages, tasks, approvals, decisions, logs
- **Redis**: queues, caching, transient agent state
- **Vector DB (e.g., pgvector/Pinecone/Weaviate)**: semantic memory retrieval

**Asynchronous Layer**
- Background workers (Celery/RQ/BullMQ) for ingestion, scoring, reminders, retries

**Platform**
- Dockerized microservices, CI/CD pipelines, tests, observability (logs/metrics/traces)
""")

with tabs[1]:
    st.subheader("DB Schema (Relational + Vector)")
    schema = {
        "users": ["id PK", "email unique", "name", "timezone", "created_at"],
        "inbox_messages": ["id PK", "user_id FK", "provider", "sender", "subject", "body", "received_at", "deadline_ts nullable"],
        "calendar_events": ["id PK", "user_id FK", "provider", "title", "start_ts", "end_ts", "raw_payload_json"],
        "tasks": ["id PK", "user_id FK", "origin_message_id FK", "title", "description", "deadline_ts", "urgency", "impact", "deadline_confidence", "priority_score", "status", "created_at"],
        "agent_actions": ["id PK", "task_id FK nullable", "action_type", "proposal_text", "status", "created_at"],
        "approvals": ["id PK", "action_id FK", "approver_user_id FK", "decision (approved/rejected)", "reason", "decided_at"],
        "decision_logs": ["id PK", "entity_type", "entity_id", "explanation_json", "created_at"],
        "audit_logs": ["id PK", "actor", "event_type", "message", "payload_json", "created_at"],
        "memory_chunks": ["id PK", "entity_type", "entity_id", "text_chunk", "metadata_json", "embedding VECTOR"]
    }
    st.json(schema)

with tabs[2]:
    st.subheader("API Contracts (Example)")
    contracts = {
        "POST /ingest/inbox/sync": {"request": {"user_id": "uuid"}, "response": {"synced": 42}},
        "POST /ingest/calendar/sync": {"request": {"user_id": "uuid"}, "response": {"synced": 15}},
        "POST /tasks/extract": {"request": {"user_id": "uuid"}, "response": {"created_tasks": 8}},
        "POST /tasks/score": {"request": {"task_id": "uuid"}, "response": {"priority_score": 54.0, "explanation": {}}},
        "GET /tasks": {"response": [{"id": "uuid", "title": "str", "priority_score": 0.0, "status": "open"}]},
        "POST /actions/propose": {"request": {"user_id": "uuid"}, "response": {"proposals": []}},
        "POST /actions/{id}/approve": {"request": {"approver_id": "uuid", "decision": "approved|rejected", "reason": "str"}, "response": {"status": "updated"}},
        "GET /logs/decisions": {"response": [{"entity_id": "uuid", "explanation": {}}]},
        "GET /logs/audit": {"response": [{"timestamp": "iso", "event_type": "str", "message": "str"}]}
    }
    st.json(contracts)

with tabs[3]:
    st.subheader("Iterative Milestone Plan")
    milestones = [
        {"Milestone": "M1 Foundations", "Scope": "Repo setup, Docker compose, Postgres/Redis, auth scaffold, CI pipeline"},
        {"Milestone": "M2 Ingestion", "Scope": "Gmail/Outlook + Calendar connectors, scheduled sync jobs"},
        {"Milestone": "M3 Task Intelligence", "Scope": "Task extraction + priority scoring + explainability payload"},
        {"Milestone": "M4 Agent Workflow", "Scope": "Action proposal engine + human approval UI/API"},
        {"Milestone": "M5 Memory Layer", "Scope": "Vector + relational memory writes/retrieval"},
        {"Milestone": "M6 Audit & Compliance", "Scope": "Decision log, immutable audit trail, traceability"},
        {"Milestone": "M7 Hardening", "Scope": "Integration tests, load tests, observability dashboards, SLOs"},
        {"Milestone": "M8 Production Rollout", "Scope": "Canary deploy, runbooks, incident workflows"}
    ]
    st.table(pd.DataFrame(milestones))

with tabs[4]:
    st.subheader("Live Streamlit Prototype (No API key)")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### Add Inbox Message")
        with st.form("add_email"):
            source = st.selectbox("Source", ["Gmail", "Outlook"])
            sender = st.text_input("Sender", "person@company.com")
            subject = st.text_input("Subject", "Please review contract today")
            body = st.text_area("Body", "Need your feedback before end of day.")
            deadline = st.date_input("Deadline", value=datetime.now().date() + timedelta(days=2))
            impact = st.slider("Impact (1-10)", 1.0, 10.0, 7.0)
            confidence = st.slider("Deadline confidence (0-1)", 0.1, 1.0, 0.8)
            submitted = st.form_submit_button("Add Message")
            if submitted:
                st.session_state.emails.append({
                    "id": make_id(),
                    "source": source,
                    "sender": sender,
                    "subject": subject,
                    "body": body,
                    "deadline": datetime.combine(deadline, datetime.min.time()).isoformat(),
                    "impact": impact,
                    "deadline_confidence": confidence
                })
                append_audit(st.session_state.audit_logs, "inbox_added", f"New inbox message from {sender}")
                st.success("Message added.")

    with col2:
        st.markdown("### Add Calendar Event")
        with st.form("add_event"):
            title = st.text_input("Title", "Focus Session")
            start_in_h = st.number_input("Starts in hours", min_value=0, max_value=240, value=24)
            duration_m = st.number_input("Duration (minutes)", min_value=15, max_value=480, value=60)
            add_evt = st.form_submit_button("Add Event")
            if add_evt:
                start_ts = datetime.now() + timedelta(hours=int(start_in_h))
                end_ts = start_ts + timedelta(minutes=int(duration_m))
                st.session_state.calendar_events.append({
                    "id": make_id(),
                    "title": title,
                    "start": start_ts.isoformat(),
                    "end": end_ts.isoformat(),
                    "attendees": ["you@company.com"]
                })
                append_audit(st.session_state.audit_logs, "calendar_added", f"Calendar event '{title}' added")
                st.success("Event added.")

    st.divider()

    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("Run Inbox Triage + Task Extraction"):
            n = triage_inbox_and_extract_tasks()
            st.success(f"Created {n} new task(s).")
    with c2:
        if st.button("Detect Calendar Conflicts"):
            conflicts = detect_calendar_conflicts()
            if conflicts:
                st.warning(f"Found {len(conflicts)} conflict(s).")
                for a, b in conflicts:
                    st.write(f"- {a['title']} overlaps with {b['title']}")
            else:
                st.success("No conflicts detected.")
    with c3:
        if st.button("Generate Agent Action Proposals"):
            propose_agent_actions()
            st.info(f"Generated {len(st.session_state.actions_queue)} pending action(s).")

    st.divider()

    st.markdown("### Tasks with Explainable Priority")
    if st.session_state.tasks:
        tasks_df = pd.DataFrame(st.session_state.tasks)[[
            "id", "title", "deadline", "urgency", "impact", "deadline_confidence", "priority_score", "status"
        ]].sort_values(by="priority_score", ascending=False)
        st.dataframe(tasks_df, use_container_width=True)

        selected_task_id = st.selectbox("Select task for explanation", [t["id"] for t in st.session_state.tasks])
        task_obj = next(t for t in st.session_state.tasks if t["id"] == selected_task_id)
        st.json(task_obj["explainability"])
    else:
        st.info("No tasks yet. Run triage first.")

    st.markdown("### Human Approval Workflow")
    if st.session_state.actions_queue:
        for i, action in enumerate(st.session_state.actions_queue):
            with st.expander(f"{action['action_type']} | {action['proposal']} | status={action['status']}"):
                col_a, col_b = st.columns(2)
                with col_a:
                    if st.button(f"Approve {action['action_id']}", key=f"approve_{i}"):
                        action["status"] = "approved"
                        append_audit(
                            st.session_state.audit_logs,
                            "action_approved",
                            f"Action {action['action_id']} approved by human",
                            actor="human_reviewer",
                            payload=action
                        )
                        st.success("Approved.")
                with col_b:
                    if st.button(f"Reject {action['action_id']}", key=f"reject_{i}"):
                        action["status"] = "rejected"
                        append_audit(
                            st.session_state.audit_logs,
                            "action_rejected",
                            f"Action {action['action_id']} rejected by human",
                            actor="human_reviewer",
                            payload=action
                        )
                        st.error("Rejected.")
    else:
        st.info("No action proposals yet.")

    st.markdown("### Memory Layer (Simulated)")
    m1, m2 = st.columns(2)
    with m1:
        st.caption("Relational memory rows")
        st.dataframe(pd.DataFrame(st.session_state.memory_relational), use_container_width=True)
    with m2:
        st.caption("Vector memory entries")
        vec_preview = pd.DataFrame([
            {"entity_id": v["entity_id"], "text": v["text"], "embedding_dim": len(v["embedding"])}
            for v in st.session_state.memory_vectors
        ])
        st.dataframe(vec_preview, use_container_width=True)

    st.markdown("### Explainable Decisions & Audit Trail")
    st.dataframe(pd.DataFrame(st.session_state.audit_logs), use_container_width=True)

    st.download_button(
        "Download Audit Log (JSON)",
        data=json.dumps(st.session_state.audit_logs, indent=2),
        file_name="audit_log.json",
        mime="application/json"
    )

st.sidebar.header("Quick Notes")
st.sidebar.write("- No API keys required")
st.sidebar.write("- Uses deterministic local logic")
st.sidebar.write("- Intended as planning/prototype foundation")