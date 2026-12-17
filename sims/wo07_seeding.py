"""WO-07 仿真：种子节点布局与冷启动（结构洞 / 饱和渗透），只用标准库。

全部是机制推演，网络规模、传播概率、阈值、批次设定都是示意值，不是对 TikTok / Instagram 真实数值的估计。

A. 种子布局 × 传播类型（假设 H1、H4）
   网络：8 个社群、每个 100 人；社群内是高聚类的环形格子（每人连左右各 3 人），社群间只有少量
   随机弱连接；每个社群另有 3 个高连接节点（额外 15 条社群内、6 条跨社群随机连接）。
   同样 k = 8 个种子，比较 7 种布局：
     random     随机 k 人
     random_2k  随机 2k 人（"多撒几颗随机种子"，Akbarpour 等的对照）
     hub        连接数最多的 k 人
     hub_spread 每个社群连接数最多的 1 人（高连接且分散）
     bridge     邻居分布在最多个其他社群的 k 人（结构洞 / 跨圈层位置的代理）
     spread     每个社群随机 1 人（分散撒种）
     cluster    同一社群里一个随机节点及其邻居，凑满 k 人（饱和渗透：在一个圈层里集中）
   两种传播：
     simple   独立级联：每个新采纳者对每个邻居有一次概率 q 的感染机会（被动观看式）
     complex  绝对阈值 3：至少 3 个邻居已采纳才采纳（拍同款、模板、挑战这类参与型行为）；
              另报阈值 2 作对照
C. 饱和后的渗透：桥的宽度（假设 H1 的延伸）
   在阈值 3 下只用 cluster 布局，改变跨社群弱连接的多少（P_CROSS），看饱和一个社群之后能否
   渗透到其他社群（Centola 等所说的"宽桥"）。
B. 推荐中介的冷启动：创作者自带种子受众的"匹配度"（假设 H2）
   平台把新内容先给一小批观看者试投，首批互动率超过阈值才扩大（WO-02 的分批试投设定）。
   首批中占比 f 的观看者是创作者自带的（粉丝、合作方粉丝），其兴趣匹配比例为 s_seed；
   其余由平台按兴趣挑选，匹配比例为 s_algo。两种口径：
     pooled     平台用首批全部观看者的互动率判定（自带种子计入判定）
     separated  平台只用非自带观看者的互动率判定（自带种子不计入；Instagram 试用 Reels
                只给非粉丝看，相当于这一口径的实验条件）
   比较 s_seed 高于、等于、低于 s_algo 时首批通过概率的变化。
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass

# ---------------- A. 网络与种子布局 ----------------

N_COMM = 8
COMM_SIZE = 100
RING_K = 3          # 社群内环形格子：每人连左右各 3 个最近的人（高聚类，类似 Centola 的格子网络）
P_CROSS = 0.10      # 每人有 0.10 的概率另有 1 条跨社群连接（弱连接，示意值）
HUBS_PER_COMM = 3   # 每个社群 3 个高连接节点
HUB_IN = 15         # 高连接节点额外的社群内随机连接数
HUB_OUT = 6         # 高连接节点额外的跨社群随机连接数


@dataclass
class Graph:
    adj: list[set[int]]
    comm: list[int]

    @property
    def n(self) -> int:
        return len(self.adj)

    def degree(self, v: int) -> int:
        return len(self.adj[v])


def make_graph(rng: random.Random, n_comm: int = N_COMM, size: int = COMM_SIZE,
               ring_k: int = RING_K, p_cross: float = P_CROSS,
               hubs_per_comm: int = HUBS_PER_COMM, hub_in: int = HUB_IN,
               hub_out: int = HUB_OUT) -> Graph:
    """社群 = 高聚类的环形格子；社群间靠少量随机弱连接与高连接节点相连。"""
    n = n_comm * size
    comm = [i // size for i in range(n)]
    adj: list[set[int]] = [set() for _ in range(n)]

    def link(a: int, b: int) -> None:
        if a != b:
            adj[a].add(b)
            adj[b].add(a)

    for c in range(n_comm):
        base = c * size
        for i in range(size):
            for d in range(1, ring_k + 1):
                link(base + i, base + (i + d) % size)
    for v in range(n):
        if rng.random() < p_cross:
            u = rng.randrange(n)
            while comm[u] == comm[v]:
                u = rng.randrange(n)
            link(v, u)
    for c in range(n_comm):
        base = c * size
        for h in rng.sample(range(base, base + size), hubs_per_comm):
            for u in rng.sample([x for x in range(base, base + size) if x != h], hub_in):
                link(h, u)
            for _ in range(hub_out):
                u = rng.randrange(n)
                while comm[u] == c:
                    u = rng.randrange(n)
                link(h, u)
    return Graph(adj=adj, comm=comm)


def bridge_score(g: Graph, v: int) -> tuple[int, int]:
    """结构洞代理：邻居所属的"其他社群"个数，平手时比连接数。"""
    others = {g.comm[u] for u in g.adj[v] if g.comm[u] != g.comm[v]}
    return (len(others), g.degree(v))


def choose_seeds(g: Graph, strategy: str, k: int, rng: random.Random) -> list[int]:
    n = g.n
    if strategy == "random":
        return rng.sample(range(n), k)
    if strategy == "random_2k":
        return rng.sample(range(n), 2 * k)
    if strategy == "hub":
        return sorted(range(n), key=lambda v: (-g.degree(v), rng.random()))[:k]
    if strategy == "bridge":
        return sorted(range(n), key=lambda v: tuple(-x for x in bridge_score(g, v)) + (rng.random(),))[:k]
    if strategy == "hub_spread":
        n_comm = max(g.comm) + 1
        picks = []
        for c in range(n_comm):
            members = [v for v in range(n) if g.comm[v] == c]
            picks.append(max(members, key=lambda v: (g.degree(v), rng.random())))
        return picks[:k]
    if strategy == "spread":
        n_comm = max(g.comm) + 1
        picks = []
        for c in range(n_comm):
            members = [v for v in range(n) if g.comm[v] == c]
            picks.append(rng.choice(members))
        rng.shuffle(picks)
        return picks[:k]
    if strategy == "cluster":
        return cluster_seeds(g, k, rng)
    raise ValueError(strategy)


def cluster_seeds(g: Graph, k: int, rng: random.Random) -> list[int]:
    """饱和渗透：从同一社群里一个随机起点做社群内广度优先，取前 k 人。"""
    for _ in range(100):
        start = rng.randrange(g.n)
        c = g.comm[start]
        seen = [start]
        seen_set = {start}
        i = 0
        while i < len(seen) and len(seen) < k:
            v = seen[i]
            i += 1
            nbrs = [u for u in g.adj[v] if g.comm[u] == c and u not in seen_set]
            rng.shuffle(nbrs)
            for u in nbrs:
                if len(seen) >= k:
                    break
                seen.append(u)
                seen_set.add(u)
        if len(seen) >= k:
            return seen
    raise RuntimeError("找不到足够大的社群内连通块")


STRATEGIES = ("random", "random_2k", "hub", "hub_spread", "bridge", "spread", "cluster")
Q_SIMPLE = 0.15     # 简单传染的单边感染概率（示意值）
THETA_COMPLEX = 3   # 复杂传染的绝对阈值（示意值；阈值 2 时几乎所有布局都能引爆，见 summarize）


@dataclass
class LayoutResult:
    mean_share: dict[str, float]          # 平均最终采纳比例
    global_rate: dict[str, float]         # 采纳比例 > 0.5 的运行占比
    communities_reached: dict[str, float]  # 平均有 >= 30% 成员采纳的社群数


def compare_layouts(seed: int, contagion: str, k: int = 8, n_graphs: int = 6,
                    runs_per_graph: int = 20, q: float = Q_SIMPLE, theta: int = THETA_COMPLEX,
                    p_cross: float = P_CROSS, strategies: tuple[str, ...] = STRATEGIES) -> LayoutResult:
    rng = random.Random(seed)
    shares: dict[str, list[float]] = {s: [] for s in strategies}
    comms: dict[str, list[int]] = {s: [] for s in strategies}
    for _ in range(n_graphs):
        g = make_graph(rng, p_cross=p_cross)
        n_comm = max(g.comm) + 1
        for s in strategies:
            for _ in range(runs_per_graph):
                seeds = choose_seeds(g, s, k, rng)
                if contagion == "simple":
                    active = _simple_set(g, seeds, q, rng)
                elif contagion == "complex":
                    active = _threshold_set(g, seeds, theta)
                else:
                    raise ValueError(contagion)
                shares[s].append(len(active) / g.n)
                per = [0] * n_comm
                for v in active:
                    per[g.comm[v]] += 1
                comms[s].append(sum(1 for c in range(n_comm) if per[c] >= 0.3 * COMM_SIZE))
    return LayoutResult(
        mean_share={s: statistics.fmean(v) for s, v in shares.items()},
        global_rate={s: sum(1 for x in v if x > 0.5) / len(v) for s, v in shares.items()},
        communities_reached={s: statistics.fmean(v) for s, v in comms.items()},
    )


def _simple_set(g: Graph, seeds: list[int], q: float, rng: random.Random) -> set[int]:
    active = set(seeds)
    frontier = list(seeds)
    while frontier:
        nxt = []
        for v in frontier:
            for u in g.adj[v]:
                if u not in active and rng.random() < q:
                    active.add(u)
                    nxt.append(u)
        frontier = nxt
    return active


def _threshold_set(g: Graph, seeds: list[int], theta: int) -> set[int]:
    """绝对阈值：已采纳邻居数 >= theta 才采纳（与 WO-02 复杂传染仿真同一口径）。"""
    active = set(seeds)
    count = [0] * g.n
    frontier = list(seeds)
    while frontier:
        nxt = []
        for v in frontier:
            for u in g.adj[v]:
                if u in active:
                    continue
                count[u] += 1
                if count[u] >= theta:
                    active.add(u)
                    nxt.append(u)
        frontier = nxt
    return active


# ---------------- B. 冷启动首批的自带种子匹配度 ----------------

P_FIT = 0.20     # 兴趣匹配观看者的互动概率（示意值）
P_MISFIT = 0.04  # 不匹配观看者的互动概率（示意值）


def batch_pass_prob(seed: int, f: float, s_seed: float, s_algo: float = 0.5,
                    n_first: int = 200, threshold: float = 0.12, mode: str = "pooled",
                    reps: int = 4000) -> float:
    """首批 n_first 次观看中 f 来自创作者自带受众；返回首批通过（互动率 > threshold）的概率。

    mode="pooled"：全部首批观看者计入判定；mode="separated"：只用平台挑选的观看者判定。
    """
    rng = random.Random(seed)
    n_seed = int(round(f * n_first))
    n_algo = n_first - n_seed
    passes = 0
    for _ in range(reps):
        k_seed = _engagements(rng, n_seed, s_seed)
        k_algo = _engagements(rng, n_algo, s_algo)
        if mode == "pooled":
            rate = (k_seed + k_algo) / n_first
        elif mode == "separated":
            rate = k_algo / n_algo if n_algo else 0.0
        else:
            raise ValueError(mode)
        if rate > threshold:
            passes += 1
    return passes / reps


def _engagements(rng: random.Random, n: int, fit_share: float) -> int:
    k = 0
    for _ in range(n):
        p = P_FIT if rng.random() < fit_share else P_MISFIT
        if rng.random() < p:
            k += 1
    return k


def expected_rate(f: float, s_seed: float, s_algo: float = 0.5) -> float:
    """期望首批互动率（pooled 口径），由设定直接决定，测试只当前提检查。"""
    def r(s: float) -> float:
        return s * P_FIT + (1 - s) * P_MISFIT
    return f * r(s_seed) + (1 - f) * r(s_algo)


def bridge_width_sweep(seed: int, p_values=(0.1, 0.3, 0.6), n_graphs: int = 6,
                       runs_per_graph: int = 20) -> dict[float, float]:
    """阈值 3、cluster 布局下，平均被渗透（>= 30% 成员采纳）的社群数随跨社群连接多少的变化。"""
    out = {}
    for p in p_values:
        r = compare_layouts(seed, "complex", p_cross=p, n_graphs=n_graphs,
                            runs_per_graph=runs_per_graph, strategies=("cluster",))
        out[p] = r.communities_reached["cluster"]
    return out


def summarize(seeds=(11, 22, 33, 44)) -> dict:
    out: dict = {"A_simple": [], "A_complex": [], "A_complex_t2": [], "C": [], "B": []}
    for sd in seeds:
        out["A_simple"].append(compare_layouts(sd, "simple"))
        out["A_complex"].append(compare_layouts(sd, "complex"))
        out["A_complex_t2"].append(compare_layouts(sd, "complex", theta=2))
        out["C"].append(bridge_width_sweep(sd))
        row = {}
        for s_seed in (0.2, 0.5, 0.8):
            for mode in ("pooled", "separated"):
                row[(s_seed, mode)] = batch_pass_prob(sd, f=0.3, s_seed=s_seed, mode=mode)
        row[("none", "pooled")] = batch_pass_prob(sd, f=0.0, s_seed=0.5, mode="pooled")
        out["B"].append(row)
    return out


if __name__ == "__main__":  # pragma: no cover
    res = summarize()
    for key in ("A_simple", "A_complex", "A_complex_t2"):
        print(key)
        for s in STRATEGIES:
            ms = [r.mean_share[s] for r in res[key]]
            cr = [r.communities_reached[s] for r in res[key]]
            print(f"  {s:10s} share {min(ms):.3f}-{max(ms):.3f}  comms {min(cr):.2f}-{max(cr):.2f}")
    print("C bridge width (cluster, theta=3):")
    for p in res["C"][0]:
        vals = [row[p] for row in res["C"]]
        print(f"  p_cross={p}: comms {min(vals):.2f}-{max(vals):.2f}")
    print("B (f=0.3, s_algo=0.5, n_first=200, threshold=0.12)")
    for k in sorted(res["B"][0].keys(), key=str):
        vals = [row[k] for row in res["B"]]
        print(f"  {k}: {min(vals):.3f}-{max(vals):.3f}")
    print("expected pooled rates:", {s: round(expected_rate(0.3, s), 4) for s in (0.2, 0.5, 0.8)})
