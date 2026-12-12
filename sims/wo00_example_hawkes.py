"""WO-00 示例仿真：指数核 Hawkes 自激点过程（Ogata thinning）。

仅作为 sims/ 目录的格式范例与门禁 (d) 的自检对象，不是研究结论。
约定：工单 WO-xx 的仿真命名为 sims/woxx_<主题>.py，测试命名为 sims/test_woxx_<主题>.py。

模型：λ(t) = μ + Σ_{t_i < t} α·β·exp(-β (t - t_i))
  - μ：外生（推荐系统冷启动注入）强度
  - α：分支比（每次互动平均引发的直接后续互动数），α < 1 时过程平稳
  - β：衰减速率
平稳期望事件数：E[N(T)] ≈ μ·T / (1 - α)
"""
from __future__ import annotations

import math
import random


def simulate_hawkes(mu: float, alpha: float, beta: float, horizon: float, seed: int | None = None) -> list[float]:
    if mu <= 0 or beta <= 0 or horizon <= 0:
        raise ValueError("mu、beta、horizon 必须为正")
    if not 0 <= alpha < 1:
        raise ValueError("分支比 alpha 必须在 [0, 1) 内，否则过程爆炸")
    rng = random.Random(seed)
    events: list[float] = []
    t = 0.0
    excite = 0.0  # Σ α β e^{-β(t - t_i)}，在当前 t 处的值
    while True:
        lam_bar = mu + excite  # 指数核下强度在两次事件之间单调下降，当前值即上界
        w = rng.expovariate(lam_bar)
        t_new = t + w
        if t_new > horizon:
            break
        excite *= math.exp(-beta * w)
        t = t_new
        if rng.random() * lam_bar <= mu + excite:
            events.append(t)
            excite += alpha * beta
    return events


def expected_count(mu: float, alpha: float, horizon: float) -> float:
    return mu * horizon / (1 - alpha)


def mean_cascade_size(alpha: float, n_roots: int, seed: int | None = None, cap: int = 100_000) -> float:
    """分支过程视角：每个事件以 Poisson(alpha) 个直接后代传播，返回平均级联规模（理论值 1/(1-alpha)）。"""
    rng = random.Random(seed)

    def poisson(lam: float) -> int:
        L, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= rng.random()
            if p <= L:
                return k
            k += 1

    total = 0
    for _ in range(n_roots):
        size, frontier = 1, 1
        while frontier and size < cap:
            children = sum(poisson(alpha) for _ in range(frontier))
            size += children
            frontier = children
        total += size
    return total / n_roots


if __name__ == "__main__":
    ev = simulate_hawkes(mu=0.5, alpha=0.6, beta=1.5, horizon=2000, seed=7)
    print(f"事件数 {len(ev)}，理论期望 {expected_count(0.5, 0.6, 2000):.0f}")
    print(f"平均级联规模 {mean_cascade_size(0.6, 5000, seed=7):.3f}，理论 {1 / (1 - 0.6):.3f}")
