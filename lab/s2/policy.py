"""Section 2 · autoscaling policies.  YOU EDIT THIS FILE (policy_queue).

A policy is called every DECIDE_EVERY seconds with an observation and a dict it may use
as memory. It returns the number of workers it wants (the controller clamps to [MIN, MAX]).

    Obs fields:
      t            seconds since start
      waiting      tasks in the queue, not started
      running      tasks being served right now
      ready        workers that finished cold start and take work
      starting     workers still in cold start (they cost money, serve nothing)
      cpu          mean CPU utilisation of ready workers, 0..1
      cold_s       cold start of one worker, seconds (from your Section 1 result)
      capacity     tasks/s one ready worker can serve
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MIN_WORKERS, MAX_WORKERS = 1, 16
DECIDE_EVERY = 5


@dataclass
class Obs:
    t: float
    waiting: int
    running: int
    ready: int
    starting: int
    cpu: float
    cold_s: float
    capacity: float


def policy_cpu(obs: Obs, mem: dict) -> int:
    """Baseline, shaped like the Kubernetes HPA: desired = ceil(current * metric / target),
    tolerance 10 %, scale-down only after the recommendation has stayed lower for 30 s."""
    target, tol, window = 0.60, 0.10, 30
    current = obs.ready + obs.starting
    ratio = obs.cpu / target
    desired = current if abs(ratio - 1) <= tol else math.ceil(current * ratio)
    hist = mem.setdefault("recs", [])
    hist.append((obs.t, desired))
    mem["recs"] = hist = [(t, d) for t, d in hist if obs.t - t <= window]
    if desired < current:
        desired = max(d for _, d in hist)
    return desired


def policy_queue(obs: Obs, mem: dict) -> int:
    """Scale from arrival rate + queue backlog, accounting for starting workers and cold start."""
    dt = max(1.0, obs.t - mem["prev_t"]) if "prev_t" in mem else float(DECIDE_EVERY)
    prev_w = mem.get("prev_w", 0)
    inst_rate = max(0.0, obs.running + (obs.waiting - prev_w) / dt)
    ema_rate = inst_rate if "ema" not in mem else 0.5 * inst_rate + 0.5 * mem["ema"]
    mem["prev_t"], mem["prev_w"], mem["ema"] = obs.t, obs.waiting, ema_rate

    cap = max(1e-6, obs.capacity)
    cur = obs.ready + obs.starting
    rate = max(inst_rate, ema_rate)

    # Proactive steady-state capacity (headroom increases slightly with longer cold start)
    target_util = 0.75 if obs.cold_s < 15.0 else 0.60
    steady = math.ceil(rate / (cap * target_util)) if rate > 0 else MIN_WORKERS

    # Backlog drain capacity: drain waiting tasks over a horizon scaled with interval/cold start
    drain_horizon = max(float(DECIDE_EVERY), min(20.0, obs.cold_s * 0.5 + DECIDE_EVERY))
    backlog_need = math.ceil((rate + obs.waiting / drain_horizon) / cap) if obs.waiting > 0 else 0

    raw = max(MIN_WORKERS, steady, backlog_need)

    # Avoid adding extra workers if committed workers will already drain the queue before cold_s
    if raw > cur and obs.cold_s >= DECIDE_EVERY:
        surplus = cur * cap - ema_rate
        if surplus > 0 and obs.waiting / surplus < obs.cold_s * 0.6:
            raw = cur

    # Scale-down hysteresis: never scale down while queue is non-empty, and hold peak over a window
    down_window = max(15.0, min(30.0, obs.cold_s))
    hist = mem.setdefault("recs", [])
    hist.append((obs.t, raw))
    mem["recs"] = hist = [(t, d) for t, d in hist if obs.t - t <= down_window]

    if obs.waiting > 0:
        return max(cur, raw)
    if raw < cur:
        return max(d for _, d in hist)
    return raw


POLICIES = {"cpu": policy_cpu, "queue": policy_queue}
