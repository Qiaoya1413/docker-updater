import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app import db
from app.updater import check_all

log = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def _job():
    log.info("scheduled check starting")
    try:
        check_all(auto_update=True, only_enabled=True)
    except Exception:
        log.exception("scheduled check failed")


def reload_schedule() -> None:
    if scheduler.get_job("global_check"):
        scheduler.remove_job("global_check")
    mode = db.get_setting("schedule.mode") or "interval"
    if mode == "cron":
        expr = db.get_setting("schedule.cron") or "0 3 * * *"
        parts = expr.split()
        if len(parts) != 5:
            log.error("invalid cron: %s", expr)
            return
        minute, hour, day, month, day_of_week = parts
        trigger = CronTrigger(
            minute=minute,
            hour=hour,
            day=day,
            month=month,
            day_of_week=day_of_week,
        )
    else:
        hours = int(db.get_setting("schedule.interval_hours") or "6")
        trigger = IntervalTrigger(hours=max(1, hours))
    scheduler.add_job(_job, trigger=trigger, id="global_check", replace_existing=True)
    log.info("schedule reloaded mode=%s", mode)


def start() -> None:
    if not scheduler.running:
        scheduler.start()
    reload_schedule()


def shutdown() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
