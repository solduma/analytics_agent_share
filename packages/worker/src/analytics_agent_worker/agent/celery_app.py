# 파일 위치: packages/worker/src/analytics_agent_worker/agent/celery_app.py
# 목적: Celery 앱 인스턴스를 생성하고 broker/backend 설정을 구성한다.

import os

from celery import Celery

from analytics_agent_worker.agent.settings import get_worker_setting_section


def _build_celery_app() -> Celery:
    cfg = get_worker_setting_section("celery")

    broker_url = os.getenv("CELERY_BROKER_URL") or cfg.get("broker_url") or "memory://"
    result_backend = os.getenv("CELERY_RESULT_BACKEND") or cfg.get("result_backend") or "cache+memory://"

    app = Celery("analytics_agent_worker", broker=broker_url, backend=result_backend)
    app.conf.update(
        task_serializer=cfg.get("task_serializer", "json"),
        result_serializer=cfg.get("result_serializer", "json"),
        accept_content=cfg.get("accept_content", ["json"]),
        task_track_started=cfg.get("task_track_started", True),
        # 1: fair dispatch — Celery does not reserve the next task until the
        #    current one finishes. Essential for long-running LLM agent tasks.
        worker_prefetch_multiplier=cfg.get("worker_prefetch_multiplier", 1),
    )
    return app


celery_app = _build_celery_app()
