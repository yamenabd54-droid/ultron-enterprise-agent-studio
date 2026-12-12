# ULTRON Enterprise Agent Studio

A local, DSGVO-first **Enterprise AI Agent Studio** implementing a clean `Build → Preview → Evaluate → Monitor` architecture in pure Python (`http.server`) with optional local **Ollama** (`127.0.0.1:11434`) inference and deterministic RAG fallback.

![ULTRON Enterprise Agent Studio — Monitor & Audit Log](linkedin_media/ultron_studio_v2_audit.png)

## Key Capabilities

- **Bilingual DE/EN Policy & Workflow Grounding:** Answers strictly from approved policy documents with exact section title and page citations (`Company_HR_Benefits_Policy_2026.txt`), plus German & English triggers for skills (`time-off-prep`) and escalation workflows.
- **Human-in-the-Loop Governance (`Yes/No` Approval Gate):**
  - Displays exact `Target Record`, `Proposed Change`, `Exact User Question`, and `Assigned Reviewer` before execution.
  - Tracks **`Actual Actor`** alongside **`Assigned Reviewer`** with a **`Delegated=True/False`** flag so team delegation never breaks accountability. *(Note: `Actual Actor` uses a dropdown simulation in this local demo; in production, it binds to authenticated SSO / Microsoft Entra ID identity.)*
- **Persistent Audit Trail & 1-Click JSON Export:** Logs every guardrail block, skill execution, approval, and rejection to `audit_log.jsonl` and exposes `GET /api/audit/export` (`ultron_audit_log.json`).
- **Isolated Evaluation Suite (`6/6` Passing):** Runs `dry_run=True` automated checks across EN/DE policy grounding, skill activation, clarification, out-of-scope blocking, and human workflow escalation without polluting production monitor metrics.
- **Zero-Dependency Runtime:** Runs on Python 3.10+ standard library only (no external packages required).

## Quick Start

```bash
python server.py
```

Open in browser: `http://127.0.0.1:8899/`

## Project Structure

- `server.py` — HTTP server, DE/EN RAG engine, Ollama integration, Human-in-the-Loop approval API, persistent JSONL audit log, and isolated `/api/evaluate` runner.
- `index.html` — 4-tab studio UI (`Build`, `Preview`, `Evaluate`, `Monitor`) with 1-click JSON audit export.
- `linkedin_media/ultron_studio_v2_audit.png` — Studio Monitor & Audit Trail screenshot.

## Author

**Mohamad Yamen Abdullah** — AI Solutions Engineer (`n8n`, `Ollama`, `Python`, `LLMs`, `AI Governance`) · Stuttgart, Germany  
- Portfolio: https://lab-ultron.netlify.app/
- LinkedIn: https://www.linkedin.com/in/mohamad-yamen-abdullah-393909370/
