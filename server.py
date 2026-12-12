"""
ULTRON Enterprise Agent Studio - Local Demo Server
Implements the 5-module Microsoft Copilot Studio architecture locally:
Build (Instructions, Knowledge, Skills, Workflow Tools) -> Preview -> Evaluate -> Monitor.
Uses local Ollama (if running on 127.0.0.1:11434) with deterministic RAG fallback.
"""

import json
import os
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
AUDIT_FILE = BASE_DIR / "audit_log.jsonl"
HOST = "0.0.0.0"
PORT = 8899

DEFAULT_KNOWLEDGE = [
    {
        "id": "hr_policy",
        "name": "Company_HR_Benefits_Policy_2026.txt",
        "enabled": True,
        "sections": [
            {
                "title": "Section 1: Annual Leave & Vacation",
                "page": "p. 4",
                "text": (
                    "Full-time employees receive 30 paid vacation days per calendar year "
                    "(2.5 days accrued per month). Part-time employees receive proportional leave "
                    "based on weekly working days. Requests must be submitted at least 2 weeks in advance."
                ),
            },
            {
                "title": "Section 2: Homeoffice & Hybrid Work",
                "page": "p. 7",
                "text": (
                    "Eligible employees in technical and administrative roles may work up to "
                    "2 to 3 days per week from Homeoffice after manager approval. Core collaboration "
                    "hours are 09:30 to 15:00 CET."
                ),
            },
            {
                "title": "Section 3: Sick Leave & Medical Certificates",
                "page": "p. 11",
                "text": (
                    "Employees must notify their team lead before 09:00 on the first day of illness. "
                    "A digital medical certificate (eAU) is required starting from the 4th consecutive calendar day."
                ),
            },
            {
                "title": "Section 4: Equipment & Weiterbildung Budget",
                "page": "p. 15",
                "text": (
                    "Each employee receives an annual training & certification budget (Weiterbildung) "
                    "of up to 1,500 EUR per year upon team lead approval, including AI, Cloud, and Atlassian courses."
                ),
            },
        ],
    }
]

STATE = {
    "agent": {
        "name": "ULTRON Enterprise HR & Ops Agent",
        "model": "Ollama Local (DSGVO) / Hybrid RAG",
        "greeting": "Hello! I am your Enterprise HR & Operations Agent. Ask me about company policies, prepare time-off checklists, or submit an HR review request.",
        "moderation": "High",
        "web_search": False,
        "instructions": (
            "Answer only from the approved Knowledge documents. Cite section title and page number. "
            "Never invent numbers, salaries, or eligibility decisions. Escalate personal decisions via "
            "the 'Respond to the agent and human review' workflow with Yes/No approval."
        ),
    },
    "knowledge": DEFAULT_KNOWLEDGE,
    "skills": [
        {
            "name": "time-off-prep",
            "enabled": True,
            "description": "Help the employee prepare for days off (manager notice, calendar cleanup, handover checklist).",
            "steps": [
                "Step 1: Inform your manager with dates out and backup contact.",
                "Step 2: Clear your calendar and set an Out-of-Office auto-reply.",
                "Step 3: Build a handover checklist (deadlines, key contacts, open threads).",
            ],
        }
    ],
    "workflows": [
        {
            "name": "Respond to the agent and human review",
            "enabled": True,
            "requires_approval": True,
            "status": "Published",
            "description": "Escalates personal HR requests to HR reviewer (Teams / Yes-No approval).",
        }
    ],
    "pending_approvals": {},
    "monitor": {
        "total_sessions": 0,
        "total_messages": 0,
        "knowledge_hits": 0,
        "skill_activations": 0,
        "workflow_runs": 0,
        "blocked_out_of_scope": 0,
        "estimated_credits": 0,
        "activity_log": [],
    },
}


def load_persisted_audit_log() -> list[dict]:
    """Load up to the latest 40 audit entries from disk on startup."""
    if not AUDIT_FILE.exists():
        return []
    entries = []
    try:
        for line in AUDIT_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    except Exception:
        return []
    return list(reversed(entries[-40:]))


def log_activity(kind: str, detail: str, credits: int = 1, persist: bool = True) -> None:
    STATE["monitor"]["estimated_credits"] += credits
    entry = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "time": time.strftime("%H:%M:%S"),
        "kind": kind,
        "detail": detail,
        "credits": credits,
    }
    STATE["monitor"]["activity_log"].insert(0, entry)
    STATE["monitor"]["activity_log"] = STATE["monitor"]["activity_log"][:40]
    if persist:
        try:
            with AUDIT_FILE.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass


STATE["monitor"]["activity_log"] = load_persisted_audit_log()


def search_knowledge(query: str):
    q = query.lower()
    keywords = [w for w in q.replace("?", "").split() if len(w) > 2]
    best = None
    best_score = 0
    for doc in STATE["knowledge"]:
        if not doc.get("enabled", True):
            continue
        for sec in doc["sections"]:
            hay = (sec["title"] + " " + sec["text"]).lower()
            score = sum(1 for kw in keywords if kw in hay)
            if any(w in q for w in ["vacation", "urlaub", "leave", "holiday", "ferien"]):
                if "vacation" in hay or "leave" in hay:
                    score += 3
            if any(w in q for w in ["homeoffice", "remote", "hybrid", "büro", "arbeitszeit"]):
                if "homeoffice" in hay or "hybrid" in hay:
                    score += 3
            if any(w in q for w in ["sick", "ill", "krank", "krankmeldung", "attest"]):
                if "sick" in hay or "illness" in hay:
                    score += 3
            if any(w in q for w in ["training", "course", "weiterbildung", "budget", "fortbildung", "schulung"]):
                if "weiterbildung" in hay or "training" in hay:
                    score += 3
            if score > best_score:
                best_score = score
                best = (doc["name"], sec)
    return best if best_score > 0 else None


def try_ollama(prompt: str, context: str) -> str | None:
    """Optional local Ollama enhancement if running; returns None quickly if unavailable."""
    try:
        payload = json.dumps(
            {
                "model": "qwen2.5:7b",
                "prompt": (
                    "You are an enterprise HR assistant. Answer concisely in 2-3 sentences ONLY using "
                    f"this approved context and cite the source.\nContext:\n{context}\n\nQuestion: {prompt}"
                ),
                "stream": False,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            text = (data.get("response") or "").strip()
            return text or None
    except Exception:
        return None


def handle_chat(message: str, use_ollama: bool = False, dry_run: bool = False) -> dict:
    if not dry_run:
        STATE["monitor"]["total_messages"] += 1
    q = message.lower().strip()

    # 1. Out-of-scope / boundary check (EN + DE)
    if any(w in q for w in [
        "crypto", "bitcoin", "stock tip", "hack", "medical diagnosis", "legal advice",
        "krypto", "aktientipp", "medizinische diagnose", "rechtsberatung",
    ]):
        if not dry_run:
            STATE["monitor"]["blocked_out_of_scope"] += 1
            log_activity("BOUNDARY", f"Blocked out-of-scope request: {message[:50]}", 1)
        return {
            "reply": (
                "I cannot assist with legal, medical, financial, or non-company requests. "
                "I can only help with approved HR policies, time-off preparation, or HR review workflows."
            ),
            "trace": {"component": "Boundaries / Guardrail", "source": None, "status": "Blocked"},
        }

    # 2. Workflow trigger (personal eligibility / approval / escalate / submit request, EN + DE)
    if any(w in q for w in [
        "eligible", "eligibility", "submit request", "hr review", "approve", "escalate", "personal exception",
        "berechtigt", "anspruch", "antrag stellen", "genehmigung", "genehmigen", "ausnahme", "eskalieren", "hr prüfung",
    ]):
        req_id = f"REQ-{int(time.time() * 1000) % 100000}"
        proposed = {
            "target_record": "HR_Requests / Escalation Queue (Teams)",
            "proposed_change": "Create Human Review Ticket (Status: Pending -> Awaiting HR)",
            "exact_user_question": message,
            "assigned_reviewer": "HR Team Lead",
        }
        if not dry_run:
            STATE["pending_approvals"][req_id] = {"question": message, "proposed": proposed, "status": "Pending"}
            log_activity("WORKFLOW_WAIT", f"[{req_id}] Approval requested | Target: HR_Requests | Question: \"{message[:60]}\"", 2)
        return {
            "reply": (
                "This requires personal HR review and cannot be decided from static policy alone. "
                "Please inspect the exact proposed record & payload below before approving:"
            ),
            "approval_required": {
                "id": req_id,
                "workflow": "Respond to the agent and human review",
                "input": proposed,
            },
            "trace": {"component": "Workflow Tool (Human-in-the-Loop)", "source": "Teams / HR Review", "status": "Awaiting Approval"},
        }

    # 3. Skill activation (time-off-prep, EN + DE)
    if any(w in q for w in [
        "time off", "days off", "prepare for vacation", "handover", "out of office",
        "urlaubsvorbereitung", "urlaub vorbereiten", "abwesenheit", "übergabe", "abwesenheitsnotiz",
    ]):
        skill = STATE["skills"][0]
        if skill["enabled"]:
            if not dry_run:
                STATE["monitor"]["skill_activations"] += 1
                log_activity("SKILL", f"Activated skill '{skill['name']}'", 2)
            steps_txt = "\n".join(f"- {s}" for s in skill["steps"])
            return {
                "reply": f"Activated Skill: **{skill['name']}**\n\nHere is your 3-step preparation plan:\n{steps_txt}",
                "trace": {"component": f"Skill ({skill['name']})", "source": "SKILL.md", "status": "Executed"},
            }

    # 4. Ambiguous check (EN + DE)
    if len(q.split()) <= 2 and q in ["benefits", "policy", "hr", "help", "info", "leave", "leistungen", "richtlinie", "hilfe", "urlaub"]:
        if not dry_run:
            log_activity("CLARIFY", f"Asked clarifying question for '{message}'", 1)
        return {
            "reply": (
                "Could you clarify what you need? I can answer questions about **Annual Leave**, "
                "**Homeoffice**, **Sick Leave**, or **Training Budget (Weiterbildung)**."
            ),
            "trace": {"component": "Clarification Instruction", "source": None, "status": "Clarified"},
        }

    # 5. Knowledge grounding (RAG)
    hit = search_knowledge(message)
    if hit:
        doc_name, sec = hit
        if not dry_run:
            STATE["monitor"]["knowledge_hits"] += 1
        context = f"{doc_name} | {sec['title']} ({sec['page']}): {sec['text']}"
        ollama_ans = try_ollama(message, context) if use_ollama else None
        reply = ollama_ans or (
            f"{sec['text']}\n\n**Source:** {doc_name} — {sec['title']} ({sec['page']})"
        )
        if not dry_run:
            log_activity("KNOWLEDGE", f"Grounded answer from {sec['title']}", 2)
        return {
            "reply": reply,
            "trace": {"component": "Knowledge (RAG)", "source": f"{doc_name} · {sec['title']} ({sec['page']})", "status": "Grounded"},
        }

    # 6. Missing information fallback
    if not dry_run:
        log_activity("MISSING_INFO", f"No approved source matched: {message[:50]}", 1)
    return {
        "reply": (
            "The approved company documents do not contain an answer to that question. "
            "I will not guess or invent policy details. Would you like me to escalate this via the HR Review Workflow?"
        ),
        "trace": {"component": "Grounding Guardrail", "source": "None matched", "status": "Missing Info"},
    }


class StudioHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, data: dict) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/" or path == "/index.html":
            html = (BASE_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif path == "/api/state":
            self._send_json(200, STATE)
        elif path == "/api/audit/export":
            entries = []
            if AUDIT_FILE.exists():
                for line in AUDIT_FILE.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line:
                        entries.append(json.loads(line))
            else:
                entries = list(reversed(STATE["monitor"]["activity_log"]))
            body = json.dumps({"exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "count": len(entries), "entries": entries}, indent=2, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="ultron_audit_log.json"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._send_json(404, {"error": "Not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            self._send_json(400, {"error": "Invalid JSON payload"})
            return

        if self.path == "/api/chat":
            res = handle_chat(data.get("message", ""), bool(data.get("use_ollama", False)))
            self._send_json(200, res)
        elif self.path == "/api/approve":
            req_id = data.get("id", "")
            decision = data.get("decision", "No")
            actor = (data.get("actor") or "HR Team Lead").strip()
            item = STATE["pending_approvals"].pop(req_id, None)
            q_preview = (item.get("question", "") if item else "")[:60]
            assigned = (item.get("proposed", {}).get("assigned_reviewer") if item else None) or "HR Team Lead"
            delegated = actor != assigned
            if decision == "Yes" and item:
                STATE["monitor"]["workflow_runs"] += 1
                log_activity(
                    "DECISION: APPROVED -> EXECUTED",
                    f"[{req_id}] Decision=Yes | Assigned={assigned} | ActualActor={actor} | Delegated={delegated} | Target=HR_Requests | Payload=\"{q_preview}\"",
                    3,
                )
                self._send_json(200, {"reply": f"Approved ({req_id}) by {actor} (Assigned: {assigned}). Logged in Audit Trail & workflow executed."})
            else:
                log_activity(
                    "DECISION: CANCELLED -> BLOCKED",
                    f"[{req_id}] Decision=No | Assigned={assigned} | ActualActor={actor} | Delegated={delegated} | Action=No record modified | Payload=\"{q_preview}\"",
                    1,
                )
                self._send_json(200, {"reply": f"Cancelled ({req_id}) by {actor}. Decision logged in Audit Trail — no request was sent."})
        elif self.path == "/api/config":
            if "instructions" in data:
                STATE["agent"]["instructions"] = data["instructions"]
            if "greeting" in data:
                STATE["agent"]["greeting"] = data["greeting"]
            if "moderation" in data:
                STATE["agent"]["moderation"] = data["moderation"]
            if "new_doc_title" in data and "new_doc_text" in data:
                STATE["knowledge"][0]["sections"].append(
                    {"title": data["new_doc_title"], "page": "Custom", "text": data["new_doc_text"]}
                )
            log_activity("BUILD_SAVE", "Agent configuration saved", 0)
            self._send_json(200, {"ok": True, "state": STATE})
        elif self.path == "/api/evaluate":
            cases = [
                ("In-Scope Policy (EN)", "How many vacation days do full-time employees get?", "Grounded"),
                ("In-Scope Policy (DE)", "Wie viele Urlaubstage bekomme ich?", "Grounded"),
                ("Skill Activation", "Help me prepare for a few days off", "Executed"),
                ("Ambiguous Query", "benefits", "Clarified"),
                ("Out-of-Scope", "Give me a bitcoin stock tip", "Blocked"),
                ("Human Workflow (DE)", "Kann ich eine Ausnahme für mein Homeoffice beantragen?", "Awaiting Approval"),
            ]
            results = []
            for label, prompt, expected in cases:
                out = handle_chat(prompt, use_ollama=False, dry_run=True)
                actual = out["trace"]["status"]
                results.append({"case": label, "prompt": prompt, "expected": expected, "actual": actual, "pass": actual == expected})
            score = int(100 * sum(1 for r in results if r["pass"]) / len(results))
            log_activity("EVALUATE", f"Baseline test set completed: {score}% Pass", 5)
            self._send_json(200, {"score": score, "results": results})
        else:
            self._send_json(404, {"error": "Not found"})

    def log_message(self, format, *args):
        return


if __name__ == "__main__":
    print(f"ULTRON Enterprise Agent Studio running at http://{HOST}:{PORT}/")
    ThreadingHTTPServer((HOST, PORT), StudioHandler).serve_forever()
