"""WO-02 仿真：短视频传播动力学的四个机制推演（假设 H1–H4）。

全部是机制推演，参数为示意值，不是对 TikTok / Instagram 生产参数的估计。只用标准库。

A. 分批试投（H2）：推荐系统先给一小批观看者，观测到的互动率达到阈值才扩大到下一批。
   前提（WO-01 审计提示）：这里的内容已经通过了召回与轻量排序的入口截断，首批曝光才会发生。
B. 推荐再注入的分支比（H1 的形式化）：旧平台 Hawkes 的自激项是用户转发；短视频平台上，
   每次互动还会抬高推荐系统给的下一批曝光。总分支比 n = n_social + n_algo。
C. 复杂传染（H3）：确定性阈值模型，比较环形格子网络与保度随机重连网络（Centola 的结构结论）。
D. 回捞（H4）：有限感兴趣人群下，首轮爆发越大，产生的副本越多，但剩余人群越少，
   二次爆发的期望规模随首轮规模先升后降。
"""
from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# A. 分批试投
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StagedConfig:
    first_batch: int = 200      # 首批曝光人数
    growth: float = 4.0         # 每过一关，下一批扩大倍数
    n_stages: int = 5           # 总关数
    threshold: float = 0.05     # 继续扩大所需的观测互动率

    def validate(self) -> None:
        if self.first_batch < 1 or self.n_stages < 1:
            raise ValueError("first_batch 与 n_stages 必须 >= 1")
        if self.growth < 1:
            raise ValueError("growth 必须 >= 1")
        if not 0 < self.threshold < 1:
            raise ValueError("threshold 必须在 (0, 1) 内")


def run_staged(q: float, cfg: StagedConfig, rng: random.Random) -> tuple[int, int]:
    """单条内容的分批试投。q 为真实单次曝光互动概率。返回 (总曝光数, 通过的关数)。"""
    cfg.validate()
    if not 0 <= q <= 1:
        raise ValueError("q 必须在 [0, 1] 内")
    views, batch = 0, float(cfg.first_batch)
    for k in range(cfg.n_stages):
        n = int(round(batch))
        eng = rng.binomialvariate(n, q)
        views += n
        if eng / n < cfg.threshold:
            return views, k
        batch *= cfg.growth
    return views, cfg.n_stages


def pass_probability(q: float, cfg: StagedConfig, trials: int = 400, seed: int | None = None) -> float:
    """通过全部关卡（"引爆"）的概率。"""
    rng = random.Random(seed)
    return sum(run_staged(q, cfg, rng)[1] == cfg.n_stages for _ in range(trials)) / trials


def first_stage_cut_rate(q: float, cfg: StagedConfig, trials: int = 2000, seed: int | None = None) -> float:
    """在首批就被截停的概率；q 高于阈值时即为误判截停率。"""
    rng = random.Random(seed)
    return sum(run_staged(q, cfg, rng)[1] == 0 for _ in range(trials)) / trials


# ---------------------------------------------------------------------------
# B. 推荐再注入的分支比
# ---------------------------------------------------------------------------


def branching_ratio(q: float, shares_per_engagement: float, algo_views_per_engagement: float) -> dict[str, float]:
    """把一条曝光引发的后续曝光数（分支比）拆成两项。

    - n_social = q * shares_per_engagement：每次曝光以概率 q 互动，每次互动经分享带来若干新曝光；
    - n_algo   = q * algo_views_per_engagement：每次互动让推荐系统追加的曝光数（分批扩大的平均效果）。
    n = n_social + n_algo；n >= 1 时为超临界（持续扩大，直到人群饱和或平台截停）。
    """
    for name, v in (("q", q), ("shares_per_engagement", shares_per_engagement),
                    ("algo_views_per_engagement", algo_views_per_engagement)):
        if v < 0:
            raise ValueError(f"{name} 不能为负")
    n_social = q * shares_per_engagement
    n_algo = q * algo_views_per_engagement
    n = n_social + n_algo
    return {"n_social": n_social, "n_algo": n_algo, "n": n,
            "expected_total_per_seed": math.inf if n >= 1 else 1.0 / (1.0 - n)}


def staged_algo_views_per_engagement(q: float, cfg: StagedConfig) -> float:
    """把分批试投折算成"每次互动追加的推荐曝光数"：通过一关时下一批 = growth * 当前批。

    达到阈值的内容，每批互动数约 q * batch，下一批增加 growth * batch 次曝光，
    折算为每次互动约 growth / q 次追加曝光；未达阈值时为 0（近似确定性，忽略抽样噪声）。
    """
    cfg.validate()
    if q <= 0:
        return 0.0
    return cfg.growth / q if q >= cfg.threshold else 0.0


# ---------------------------------------------------------------------------
# C. 复杂传染：阈值模型
# ---------------------------------------------------------------------------


def ring_lattice(n: int, k: int) -> list[set[int]]:
    """环形格子：每个节点与左右各 k/2 个邻居相连（高聚类）。"""
    if k % 2 or k < 2 or n <= k:
        raise ValueError("k 必须为 >= 2 的偶数且 n > k")
    adj = [set() for _ in range(n)]
    for i in range(n):
        for d in range(1, k // 2 + 1):
            j = (i + d) % n
            adj[i].add(j)
            adj[j].add(i)
    return adj


def rewire_degree_preserving(adj: list[set[int]], swaps: int, rng: random.Random) -> list[set[int]]:
    """保度双边交换：度分布不变，聚类与局部结构被打散（随机网络对照）。"""
    g = [set(s) for s in adj]
    edges = sorted({(min(i, j), max(i, j)) for i in range(len(g)) for j in g[i]})
    done = attempts = 0
    while done < swaps and attempts < swaps * 20:
        attempts += 1
        i1, i2 = rng.randrange(len(edges)), rng.randrange(len(edges))
        a, b = edges[i1]
        c, d = edges[i2]
        if rng.random() < 0.5:
            c, d = d, c
        if len({a, b, c, d}) < 4 or d in g[a] or b in g[c]:
            continue
        g[a].discard(b); g[b].discard(a); g[c].discard(d); g[d].discard(c)
        g[a].add(d); g[d].add(a); g[c].add(b); g[b].add(c)
        edges[i1] = (min(a, d), max(a, d))
        edges[i2] = (min(c, b), max(c, b))
        done += 1
    return g


def threshold_spread(adj: list[set[int]], seeds: set[int], theta: int) -> tuple[float, int]:
    """确定性阈值扩散：节点有 >= theta 个已采纳邻居时在下一步采纳。返回 (最终采纳比例, 步数)。"""
    if theta < 1:
        raise ValueError("theta 必须 >= 1")
    adopted = set(seeds)
    steps = 0
    while True:
        new = {v for u in adopted for v in adj[u]
               if v not in adopted and sum(w in adopted for w in adj[v]) >= theta}
        if not new:
            return len(adopted) / len(adj), steps
        adopted |= new
        steps += 1


def compare_networks(n: int = 400, k: int = 6, theta: int = 2, n_seeds: int = 4,
                     trials: int = 10, seed: int | None = None) -> dict[str, float]:
    """种子为一个节点及其相邻节点（与 Centola 2010 的种子方式一致）。返回两种网络的平均采纳比例与步数。"""
    rng = random.Random(seed)
    lat = ring_lattice(n, k)
    out = {"lattice_reach": 0.0, "lattice_steps": 0.0, "random_reach": 0.0, "random_steps": 0.0}
    for _ in range(trials):
        start = rng.randrange(n)
        seeds = {(start + d) % n for d in range(n_seeds)}
        r, s = threshold_spread(lat, seeds, theta)
        out["lattice_reach"] += r / trials
        out["lattice_steps"] += s / trials
        rnd = rewire_degree_preserving(lat, swaps=n * k, rng=rng)
        r, s = threshold_spread(rnd, seeds, theta)
        out["random_reach"] += r / trials
        out["random_steps"] += s / trials
    return out


# ---------------------------------------------------------------------------
# D. 回捞：有限人群下的二次爆发
# ---------------------------------------------------------------------------


def sir_final_fraction(r0: float, tol: float = 1e-12) -> float:
    """SIR 最终规模方程 z = 1 - exp(-r0 z) 的正根；r0 <= 1 时返回 0。"""
    if r0 < 0:
        raise ValueError("r0 不能为负")
    if r0 <= 1:
        return 0.0
    z = 1.0
    for _ in range(10_000):
        z_new = 1.0 - math.exp(-r0 * z)
        if abs(z_new - z) < tol:
            return z_new
        z = z_new
    return z


def recurrence_expectation(r1: float, pool: int = 100_000, seeds: int = 50,
                           copies_per_view: float = 2e-4) -> dict[str, float]:
    """首轮有效再生数 r1 下，二次爆发的期望规模。

    - 首轮规模 b1：超临界时为 pool * z(r1)，亚临界时为 seeds / (1 - r1)；
    - 首轮之后出现副本（转载、二创、同音频）带来新的外生冲击，至少出现一次的概率 1 - exp(-copies_per_view * b1)；
    - 二次爆发在剩余人群上展开，有效再生数按剩余比例缩小：r2 = r1 * (1 - b1 / pool)；
    - 二次爆发规模：r2 > 1 时为剩余人群 * z(r2)，否则为一次冲击的亚临界级联 seeds / (1 - r2)。
    回捞的期望规模 = P(有副本) * 二次规模。
    """
    if r1 < 0 or pool < 1 or seeds < 1:
        raise ValueError("参数非法")
    if r1 > 1:
        b1 = pool * sir_final_fraction(r1)
    else:
        b1 = min(pool, seeds / (1 - r1)) if r1 < 1 else float(pool)
    b1 = max(b1, float(seeds))
    remaining = max(0.0, pool - b1)
    r2 = r1 * remaining / pool
    if r2 > 1:
        b2 = remaining * sir_final_fraction(r2)
    else:
        b2 = min(remaining, seeds / (1 - r2)) if r2 < 1 else remaining
    p_copy = 1.0 - math.exp(-copies_per_view * b1)
    return {"b1": b1, "r2": r2, "p_copy": p_copy, "b2": b2, "expected_recurrence": p_copy * b2}


def recurrence_curve(r_values: list[float], **kw) -> list[tuple[float, float, float]]:
    """返回 [(r1, 首轮规模, 回捞期望规模)]。"""
    out = []
    for r in r_values:
        e = recurrence_expectation(r, **kw)
        out.append((r, e["b1"], e["expected_recurrence"]))
    return out


def main() -> None:  # pragma: no cover - 手动运行时打印报告引用的数字
    cfg = StagedConfig()
    print("A. 分批试投（首批 200、扩大 4 倍、5 关、阈值 0.05）")
    for q in (0.03, 0.04, 0.05, 0.06, 0.07, 0.08):
        print(f"  q={q:.2f} 引爆概率={pass_probability(q, cfg, trials=2000, seed=1):.3f}")
    for fb in (50, 200, 800):
        c = StagedConfig(first_batch=fb)
        print(f"  首批 {fb}：q=0.06 首批截停率={first_stage_cut_rate(0.06, c, seed=2):.3f}")
    print("B. 分支比（q=0.06，每次互动分享带来 0.5 次曝光）")
    a = staged_algo_views_per_engagement(0.06, cfg)
    print(" ", branching_ratio(0.06, 0.5, a))
    print(" ", branching_ratio(0.06, 0.5, 0.0))
    print("C. 复杂传染（n=400, k=6）")
    for th in (1, 2):
        print(f"  theta={th}:", compare_networks(theta=th, seed=4))
    print("D. 回捞")
    for r, b1, er in recurrence_curve([0.8, 0.95, 1.05, 1.1, 1.2, 1.5, 2.0, 3.0, 5.0]):
        print(f"  r1={r:.2f} 首轮={b1:.0f} 回捞期望={er:.0f}")


if __name__ == "__main__":  # pragma: no cover
    main()
