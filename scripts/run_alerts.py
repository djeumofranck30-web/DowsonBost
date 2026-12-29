#!/usr/bin/env python3
"""E-mails and clean-up of the scheduler (called by scripts/run_scheduler.py).

Analysis summaries, follow-up reminders, summaries of Monday, new-offer alerts, offers of companies, trial periods, incident
e-mail to the administrators, then deletion of the analyses past the retention period.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from config import load_env_file

    load_env_file(ROOT / ".env")
    from auth import init_db
    from database import configure_database
    from observability import setup_logging
    from services.admin_week import run_due_admin_week
    from services.analysis_digest import run_due_analysis_digests
    from services.company_api import run_due_webhook_calls
    from services.company_offer_alerts import run_due_company_offer_alerts
    from services.company_offer_closing import run_due_company_offer_closings
    from services.company_week import run_due_company_weeks
    from services.data_retention import purge_old_data
    from services.followup_reminders import run_due_followup_reminders
    from services.inactive_accounts import run_due_inactive_accounts
    from services.incident_alerts import record_backup_incident, run_due_incident_alerts
    from services.interviews import run_due_interview_reminders
    from services.my_week import run_due_week_summaries
    from services.new_job import run_due_trial_reminders
    from services.offer_watch import run_due_offer_watches
    from services.refused_applications import run_due_refused_applications
    from services.ai_costs import run_budget_alert
    from services.school_events import run_due_event_reminders
    from services.school_outcomes import run_due_outcome_questions
    from services.school_week import run_due_school_weeks
    from services.site_health import record_tasks_done
    from services.talent_pool import run_due_pool_reminders

    setup_logging()
    configure_database(
        os.environ.get("DATABASE_URL", ""),
        password=os.environ.get("DATABASE_PASSWORD", ""),
    )
    init_db()
    print(f"Analysis summaries: {run_due_analysis_digests()}", flush=True)
    # Before the reminders: nobody follows up an application that never arrived.
    print(f"Refused applications: {run_due_refused_applications()}", flush=True)
    print(f"Follow-up reminders: {run_due_followup_reminders()}", flush=True)
    print(f"Summaries of the week: {run_due_week_summaries()}", flush=True)
    print(f"New-offer alerts: {run_due_offer_watches()}", flush=True)
    print(f"Company offers: {run_due_company_offer_alerts()}", flush=True)
    print(f"Company offers without a date: {run_due_company_offer_closings()}", flush=True)
    print(f"Weeks of the companies: {run_due_company_weeks()}", flush=True)
    print(f"Weeks of the schools: {run_due_school_weeks()}", flush=True)
    print(f"Former students asked about their work: {run_due_outcome_questions()}", flush=True)
    print(f"Week of the administrators: {run_due_admin_week()}", flush=True)
    print(f"People to write to again: {run_due_pool_reminders()}", flush=True)
    print(f"Calls to the recruitment software: {run_due_webhook_calls()}", flush=True)
    print(f"Budget of the AI: {run_budget_alert()}", flush=True)
    print(f"Reminders of the events: {run_due_event_reminders()}", flush=True)
    print(f"Interview reminders: {run_due_interview_reminders()}", flush=True)
    print(f"Trial period reminders: {run_due_trial_reminders()}", flush=True)
    print(f"Backup problem found: {record_backup_incident()}", flush=True)
    print(f"Incident e-mail: {run_due_incident_alerts()}", flush=True)
    print(f"Unused accounts: {run_due_inactive_accounts()}", flush=True)
    print(f"Old data deleted: {purge_old_data()}", flush=True)
    record_tasks_done()  # last: a task that fails above must be seen
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
