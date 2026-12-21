"""Priority queue + single worker for multi-step agent tasks."""
from __future__ import annotations

import itertools
import queue
import threading
import time
import traceback
from enum import IntEnum


class TaskPriority(IntEnum):
    HIGH = 0
    NORMAL = 1
    LOW = 2


class TaskQueue:
    def __init__(self) -> None:
        self._q: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = itertools.count(1)
        self._tasks: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None

    def submit(self, goal: str, priority: TaskPriority = TaskPriority.NORMAL, speak=None, player=None) -> str:
        n = next(self._seq)
        task_id = f"T{n:03d}"
        with self._lock:
            self._tasks[task_id] = {"goal": goal, "status": "queued", "created": time.time(), "result": None}
        self._q.put((int(priority), n, task_id, goal, speak, player))
        self._ensure_worker()
        return task_id

    def status(self, task_id: str | None = None):
        with self._lock:
            if task_id:
                return dict(self._tasks.get(task_id, {}))
            return {k: dict(v) for k, v in self._tasks.items()}

    def _ensure_worker(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._worker = threading.Thread(target=self._run, daemon=True, name="hexed-agent")
        self._worker.start()

    def _run(self) -> None:
        from agent.executor import run_goal
        while True:
            try:
                _, _, task_id, goal, speak, player = self._q.get(timeout=300)
            except queue.Empty:
                return  # worker restarts on next submit
            self._tasks[task_id]["status"] = "running"
            try:
                result = run_goal(goal, player=player, speak=speak)
                self._tasks[task_id].update(status="done", result=result)
            except Exception as e:
                traceback.print_exc()
                self._tasks[task_id].update(status="failed", result=str(e))
                if speak:
                    speak(f"[TASK COMPLETE] The goal '{goal}' failed: {str(e)[:150]}. Tell the user briefly.")


_queue: TaskQueue | None = None


def get_queue() -> TaskQueue:
    global _queue
    if _queue is None:
        _queue = TaskQueue()
    return _queue
