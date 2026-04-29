from __future__ import annotations

from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from app.models.agent import AgentRecord


def parse_schedule(schedule: str | None) -> CronTrigger | None:
    if not schedule:
        return None
    lower = schedule.lower().strip()
    if lower.startswith("daily "):
        hour, minute = lower.split()[1].split(":")
        return CronTrigger(hour=int(hour), minute=int(minute))
    if lower.startswith("weekly "):
        _, day, time_value = lower.split()
        hour, minute = time_value.split(":")
        return CronTrigger(day_of_week=day[:3], hour=int(hour), minute=int(minute))
    return None


class AgentScheduler:
    def __init__(self) -> None:
        self.scheduler = BackgroundScheduler()
        self.started = False

    def start(self) -> None:
        if not self.started:
            self.scheduler.start()
            self.started = True

    def sync_agent(self, agent: AgentRecord, callback) -> datetime | None:
        trigger = parse_schedule(agent.schedule)
        job_id = f"agent-{agent.id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
        if trigger is None or not agent.schedule_enabled:
            return None
        job = self.scheduler.add_job(callback, trigger=trigger, id=job_id, replace_existing=True, args=[agent.id])
        return job.next_run_time
