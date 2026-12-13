"""WO-01 仿真：多阶段推荐漏斗的截断效应（假设 H3）。

模型（机制推演，不是对平台参数的估计）：
- 候选池 N 条内容，每条有"重排序器眼中的真实价值" V ~ N(0, 1)；
- 检索阶段打分 R = rho_r * V + sqrt(1 - rho_r^2) * e1，按 R 保留前 k_retrieval 条；
- 轻量排序阶段打分 L = rho_l * V + sqrt(1 - rho_l^2) * e2，在检索结果中按 L 保留前 k_light 条
  （Meta Reels Chaining 系统卡披露轻量模型选出约 100 条，Explore 二阶排序处理约 100 条）；
- 重排序器在 k_light 条里按 V 精确排序，输出前 k 条。

指标：真实 top-k（按 V 在全池排序）中有多少比例最终进入输出 top-k（存活率）。
重排序器再准，也看不到在前两个阶段已被淘汰的内容。

只用标准库。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class FunnelConfig:
    n_pool: int = 5000
    k_retrieval: int = 1000
    k_light: int = 100
    k_final: int = 10
    rho_retrieval: float = 0.6
    rho_light: float = 0.6

    def validate(self) -> None:
        if not (self.n_pool >= self.k_retrieval >= self.k_light >= self.k_final >= 1):
            raise ValueError("漏斗宽度必须满足 n_pool >= k_retrieval >= k_light >= k_final >= 1")
        for name in ("rho_retrieval", "rho_light"):
            r = getattr(self, name)
            if not (0.0 <= r <= 1.0):
                raise ValueError(f"{name} 必须在 [0, 1] 内")


def _noisy(v: float, rho: float, rng: random.Random) -> float:
    return rho * v + math.sqrt(max(0.0, 1.0 - rho * rho)) * rng.gauss(0.0, 1.0)


def run_once(cfg: FunnelConfig, rng: random.Random) -> float:
    """单次漏斗，返回真实 top-k 的存活率。"""
    cfg.validate()
    values = [rng.gauss(0.0, 1.0) for _ in range(cfg.n_pool)]
    idx = range(cfg.n_pool)
    true_top = set(sorted(idx, key=lambda i: values[i], reverse=True)[: cfg.k_final])
    r = [_noisy(values[i], cfg.rho_retrieval, rng) for i in idx]
    retrieved = sorted(idx, key=lambda i: r[i], reverse=True)[: cfg.k_retrieval]
    light = {i: _noisy(values[i], cfg.rho_light, rng) for i in retrieved}
    shortlist = sorted(retrieved, key=lambda i: light[i], reverse=True)[: cfg.k_light]
    final = sorted(shortlist, key=lambda i: values[i], reverse=True)[: cfg.k_final]
    return len(true_top.intersection(final)) / cfg.k_final


def survival_rate(cfg: FunnelConfig, trials: int = 50, seed: int = 0) -> float:
    """多次蒙特卡洛的平均存活率。"""
    if trials < 1:
        raise ValueError("trials 必须 >= 1")
    rng = random.Random(seed)
    return sum(run_once(cfg, rng) for _ in range(trials)) / trials


def sweep_rho_light(rhos, base: FunnelConfig | None = None, trials: int = 50, seed: int = 0):
    """固定检索阶段，扫描轻量阶段相关系数，返回 [(rho_light, 存活率)]。"""
    base = base or FunnelConfig()
    out = []
    for rho in rhos:
        cfg = FunnelConfig(base.n_pool, base.k_retrieval, base.k_light, base.k_final,
                           base.rho_retrieval, rho)
        out.append((rho, survival_rate(cfg, trials, seed)))
    return out


if __name__ == "__main__":
    base = FunnelConfig(rho_retrieval=0.9)
    for rho, s in sweep_rho_light([0.0, 0.3, 0.6, 0.8, 0.95, 1.0], base, trials=40):
        print(f"rho_light={rho:.2f}  真实 top-10 存活率={s:.2f}")
