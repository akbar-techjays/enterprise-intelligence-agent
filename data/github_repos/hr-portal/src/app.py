"""Flask web app for the HR portal: onboarding and approval workflows.

State is held in memory (demo only; it resets on restart). Emails go through
src/mailer/smtp_sender.py, so they use SMTP_HOST / SMTP_PORT.
"""
from __future__ import annotations

import itertools

from flask import Flask, abort, jsonify, redirect, render_template_string, request, url_for

from src.approvals.approval import ApprovalRequest
from src.onboarding.workflow import Onboarding

app = Flask(__name__)

onboardings: dict[str, Onboarding] = {}
approvals: dict[str, ApprovalRequest] = {}
_ids = itertools.count(1)

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>HR Portal</title>
<style>
 body{font:15px system-ui,sans-serif;max-width:880px;margin:24px auto;padding:0 16px;color:#222}
 h1{margin-bottom:4px} section{border:1px solid #ddd;border-radius:8px;padding:12px 16px;margin:16px 0}
 table{border-collapse:collapse;width:100%} td,th{border-bottom:1px solid #eee;padding:6px;text-align:left}
 input{padding:4px} form.inline{display:inline} .err{color:#b00020}
</style></head><body>
<h1>HR Portal</h1><p>Demo data in memory. Emails go to {{ smtp }}.</p>
{% if error %}<p class="err">{{ error }}</p>{% endif %}

<section><h2>Onboarding</h2>
<form method="post" action="{{ url_for('create_onboarding') }}">
 <input name="employee_email" placeholder="new hire email" required>
 <input name="manager_email" placeholder="manager email" required>
 <button>Start onboarding</button></form>
<table><tr><th>ID</th><th>Employee</th><th>Current step</th><th>Completed</th><th></th></tr>
{% for id, o in onboardings.items() %}<tr><td>{{ id }}</td><td>{{ o.employee_email }}</td>
 <td>{{ o.current.value }}</td><td>{{ o.completed|map(attribute='value')|join(', ') }}</td>
 <td>{% if o.current.value != 'completed' %}<form class="inline" method="post"
   action="{{ url_for('advance_onboarding', oid=id) }}"><button>Advance</button></form>{% endif %}</td></tr>
{% endfor %}</table></section>

<section><h2>Approvals</h2>
<form method="post" action="{{ url_for('create_approval') }}">
 <input name="requester" placeholder="requester email" required>
 <select name="kind"><option>equipment</option><option>access</option><option>leave</option></select>
 <input name="approvers" placeholder="approvers, in order (comma separated)" size="34" required>
 <button>Request</button></form>
<table><tr><th>ID</th><th>Requester</th><th>Kind</th><th>Status</th><th>Next approver</th><th></th></tr>
{% for id, a in approvals.items() %}<tr><td>{{ id }}</td><td>{{ a.requester }}</td><td>{{ a.kind }}</td>
 <td>{{ a.status.value }}</td><td>{{ a.next_approver() or '-' }}</td>
 <td>{% if a.status.value == 'pending' and a.next_approver() %}
  {% for label, val in [('Approve', '1'), ('Reject', '0')] %}<form class="inline" method="post"
   action="{{ url_for('decide_approval', aid=id) }}"><input type="hidden" name="approver"
   value="{{ a.next_approver() }}"><input type="hidden" name="approve" value="{{ val }}">
   <button>{{ label }}</button></form>{% endfor %}{% endif %}</td></tr>
{% endfor %}</table></section>
<p><a href="{{ url_for('state') }}">JSON state</a></p>
</body></html>"""


def _page(error: str | None = None, status: int = 200):
    from src.mailer.smtp_sender import SMTP_HOST, SMTP_PORT
    html = render_template_string(PAGE, onboardings=onboardings, approvals=approvals,
                                  error=error, smtp=f"{SMTP_HOST}:{SMTP_PORT}")
    return html, status


@app.get("/")
def index():
    return _page()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/state")
def state():
    return jsonify(
        onboardings={k: {"employee": o.employee_email, "manager": o.manager_email,
                         "current": o.current.value, "completed": [s.value for s in o.completed]}
                     for k, o in onboardings.items()},
        approvals={k: {"requester": a.requester, "kind": a.kind, "approvers": a.approvers,
                       "status": a.status.value, "next_approver": a.next_approver()}
                   for k, a in approvals.items()},
    )


@app.post("/onboardings")
def create_onboarding():
    oid = f"ONB-{next(_ids)}"
    onboardings[oid] = Onboarding(request.form["employee_email"], request.form["manager_email"])
    return redirect(url_for("index"))


@app.post("/onboardings/<oid>/advance")
def advance_onboarding(oid: str):
    o = onboardings.get(oid) or abort(404)
    try:
        o.advance()
    except ValueError as exc:
        return _page(str(exc), 409)
    return redirect(url_for("index"))


@app.post("/approvals")
def create_approval():
    approvers = [a.strip() for a in request.form["approvers"].split(",") if a.strip()]
    if not approvers:
        return _page("at least one approver is required", 400)
    aid = f"REQ-{next(_ids)}"
    approvals[aid] = ApprovalRequest(aid, request.form["requester"], request.form["kind"], approvers)
    return redirect(url_for("index"))


@app.post("/approvals/<aid>/decide")
def decide_approval(aid: str):
    a = approvals.get(aid) or abort(404)
    try:
        a.decide(request.form["approver"], request.form.get("approve") == "1")
    except PermissionError as exc:
        return _page(str(exc), 403)
    return redirect(url_for("index"))
