"""WO-08 仿真：破圈机制与跨平台溢出，只用标准库。

全部是机制推演，网络规模、传播概率、阈值、推荐曝光数与时滞都是示意值，
不是对 TikTok / Instagram 真实数值的估计。

A. 早期采纳者的社群分布能否预测破圈（假设 H1；对应 Weng 等 2013/2014 的方向）
   网络：10 个社群、每个 100 人；社群内是高聚类的环形格子（每人连左右各 3 人），
   每人另有 P_CROSS 的概率有 1 条跨社群弱连接。
   一半内容按简单传染传播（被动观看式：每次接触以概率 q 采纳，q 随内容不同），
   一半按阈值 2 的复杂传染传播（参与型：至少 2 个不同来源接触才采纳，之后以概率 a 采纳）。
   另有推荐曝光：每个新采纳者带来 R_EXPLORE 次平台推荐曝光，落在全网随机的人身上
   （推荐的"探索"部分，TikTok 官方称会有意穿插用户表达兴趣之外的内容）。
   推荐曝光取 0（只有关注 / 好友网络，接近 Weng 等研究的 Twitter 场景）、0.1、0.5 三档。
   只看前 50 名采纳者，比较三个早期特征对"最终规模进入前 20%"的区分力（AUC）：
     n_comm   前 50 名采纳者分布在几个社群
     speed    达到 50 名采纳者用了几轮（越少越快，取负号）
     both     两者合成的简单打分
A2. 推荐曝光的落点：随机撒开还是集中在一个相邻兴趣圈（假设 H2）
   关掉跨社群弱连接（只有推荐曝光能跨圈），每个新采纳者平均 0.5 次推荐曝光，比较两种落点下被"渗透"的社群数
   （社群内采纳 >= 50% 记为渗透）：
     random     每次推荐曝光落在全网随机的人
     clustered  每次推荐曝光落在采纳者所在社群的"相邻兴趣圈"（编号 + 1 的社群）里随机的人
   分别在简单传染（q = 0.3）与阈值 2 的复杂传染（a = 0.9）下比较。
B. 跨平台溢出的归因：为什么"先在平台 A 爆、后在外部上榜"不能说明溢出（假设 H3）
   N 首歌各自在某天受到一次外部需求冲击 D（重尾，对数正态），冲击同时推高平台 A 的热度
   与外部（流媒体、榜单）的需求；平台 A 反应快（时滞 0–4 天），外部上榜慢（时滞 5–20 天）。
   平台 A 爆红对外部需求的真实溢出为 beta（beta = 0 表示没有溢出）。比较三种读法：
     viral_first  平台 A 上有的歌里，上榜歌曲中"先在平台 A 爆"的比例（平台报告常用的读法）
     naive_gap    在平台 A 爆过的歌与没爆过的歌的上榜率之差（观察性比较）
     holdout_gap  随机一半歌曲不在平台 A 上（类似 UMG 撤出 TikTok 的自然实验），可上与不可上
                  两组的上榜率之差
B2. 估计量的选择：重尾结果下"每首歌平均"与"按流量加权"可以符号相反（只作口径示例）
   处理效应按设定在头部歌曲为负、长尾歌曲为小幅正（替代），比较不加权对数均值与按流量加权
   的比例变化。符号相反由设定直接决定，测试只当前提检查，不当发现。
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass

# ---------------- 网络 ----------------

N_COMM = 10
COMM_SIZE = 100
RING_K = 3          # 社群内环形格子：每人连左右各 3 人
P_CROSS = 0.10      # 每人以 0.10 的概率另有 1 条跨社群弱连接（示意值）
R_EXPLORE = 0.5     # 每个新采纳者平均带来的平台推荐曝光次数（示意值）
EARLY_N = 50        # 早期窗口：前 50 名采纳者（Weng 等 2013 用每个话题标签的前 50 条推文算特征）
MAX_ROUNDS = 60


@dataclass
class Graph:
    adj: list[set[int]]
    comm: list[int]

    @property
    def n(self) -> int:
        return len(self.adj)


def make_graph(rng: random.Random, n_comm: int = N_COMM, size: int = COMM_SIZE,
               ring_k: int = RING_K, p_cross: float = P_CROSS) -> Graph:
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
            while True:
                u = rng.randrange(n)
                if comm[u] != comm[v]:
                    break
            link(v, u)
    return Graph(adj, comm)


@dataclass
class Cascade:
    adopters_in_order: list[int]
    rounds_to_early: int | None
    final_size: int
    kind: str


def run_cascade(g: Graph, rng: random.Random, kind: str, q: float, a: float = 0.9,
                theta: int = 2, r_explore: float = R_EXPLORE, target_comm: int | None = None,
                seed_size: int = 3, seed_comm: int | None = None) -> Cascade:
    """kind = 'simple'：每次接触（网络邻居或推荐曝光）以概率 q 采纳；
    kind = 'complex'：累计 >= theta 个不同来源的接触后，以概率 a 采纳（只判定一次）。
    target_comm 不为 None 时，推荐曝光只落在该社群（clustered），否则落在全网随机的人（random）。
    种子：同一社群里相邻的 seed_size 人；seed_comm 为 None 时随机抽社群。"""
    n = g.n
    if seed_comm is None:
        seed_comm = rng.randrange(N_COMM)
    start = seed_comm * COMM_SIZE + rng.randrange(COMM_SIZE)
    seeds = [seed_comm * COMM_SIZE + (start - seed_comm * COMM_SIZE + d) % COMM_SIZE
             for d in range(seed_size)]
    adopted = [False] * n
    decided = [False] * n
    sources: list[set[int]] = [set() for _ in range(n)]
    order: list[int] = []
    for s in seeds:
        adopted[s] = True
        decided[s] = True
        order.append(s)
    frontier = list(seeds)
    rounds_to_early = 0 if len(order) >= EARLY_N else None
    rnd = 0
    while frontier and rnd < MAX_ROUNDS:
        rnd += 1
        exposures: list[tuple[int, int]] = []   # (被接触者, 来源)
        for v in frontier:
            for u in g.adj[v]:
                exposures.append((u, v))
            k = int(r_explore) + (1 if rng.random() < r_explore - int(r_explore) else 0)
            for _ in range(k):
                if target_comm is None:
                    u = rng.randrange(n)
                else:
                    # clustered：落在采纳者所在社群的"相邻兴趣圈"（编号 + target_comm）里
                    tc = (g.comm[v] + target_comm) % N_COMM
                    u = tc * COMM_SIZE + rng.randrange(COMM_SIZE)
                exposures.append((u, v))
        new: list[int] = []
        if kind == "simple":
            for u, _src in exposures:
                if not adopted[u] and rng.random() < q:
                    adopted[u] = True
                    new.append(u)
        else:
            touched = set()
            for u, src in exposures:
                if not decided[u]:
                    sources[u].add(src)
                    touched.add(u)
            for u in touched:
                if not decided[u] and len(sources[u]) >= theta:
                    decided[u] = True
                    if rng.random() < a:
                        adopted[u] = True
                        new.append(u)
        rng.shuffle(new)
        order.extend(new)
        if rounds_to_early is None and len(order) >= EARLY_N:
            rounds_to_early = rnd
        frontier = new
    return Cascade(order, rounds_to_early, len(order), kind)


def auc(pos: list[float], neg: list[float]) -> float:
    """Mann-Whitney 形式的 AUC：随机一正一负，正例得分更高的概率（相等记 0.5）。"""
    if not pos or not neg:
        return float("nan")
    wins = 0.0
    for p in pos:
        for q in neg:
            if p > q:
                wins += 1
            elif p == q:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def early_features(g: Graph, c: Cascade) -> dict[str, float]:
    early = c.adopters_in_order[:EARLY_N]
    n_comm = len({g.comm[v] for v in early})
    speed = -float(c.rounds_to_early)
    return {"n_comm": float(n_comm), "speed": speed}


def predictability(seed: int, n_graphs: int = 3, memes_per_graph: int = 120,
                   top_frac: float = 0.2, r_explore: float = R_EXPLORE) -> dict[str, float]:
    """推演 A：只保留达到 50 名采纳者的内容，按最终规模取前 top_frac 为"破圈"，算各特征的 AUC。"""
    rng = random.Random(seed)
    rows: list[tuple[dict[str, float], int, str]] = []
    for _ in range(n_graphs):
        g = make_graph(rng)
        for i in range(memes_per_graph):
            if i % 2 == 0:
                c = run_cascade(g, rng, "simple", q=rng.uniform(0.15, 0.35), r_explore=r_explore)
            else:
                c = run_cascade(g, rng, "complex", q=0.0, a=rng.uniform(0.5, 1.0),
                                r_explore=r_explore)
            if c.rounds_to_early is None:
                continue
            rows.append((early_features(g, c), c.final_size, c.kind))
    sizes = sorted(r[1] for r in rows)
    cut = sizes[int(len(sizes) * (1 - top_frac))]
    labels = [1 if r[1] >= cut else 0 for r in rows]
    # 两个特征标准化后相加，作为合成打分
    def z(key: str) -> list[float]:
        vals = [r[0][key] for r in rows]
        m, s = statistics.mean(vals), statistics.pstdev(vals) or 1.0
        return [(x - m) / s for x in vals]
    scores = {"n_comm": [r[0]["n_comm"] for r in rows],
              "speed": [r[0]["speed"] for r in rows]}
    zc, zs = z("n_comm"), z("speed")
    scores["both"] = [a + b for a, b in zip(zc, zs)]
    out: dict[str, float] = {"n": float(len(rows)), "viral_simple_share":
                             sum(1 for r, l in zip(rows, labels) if l and r[2] == "simple")
                             / max(1, sum(labels))}
    for k, sc in scores.items():
        pos = [s for s, l in zip(sc, labels) if l]
        neg = [s for s, l in zip(sc, labels) if not l]
        out[k] = auc(pos, neg)
    out["mean_ncomm_viral"] = statistics.mean(r[0]["n_comm"] for r, l in zip(rows, labels) if l)
    out["mean_ncomm_other"] = statistics.mean(r[0]["n_comm"] for r, l in zip(rows, labels) if not l)
    return out


# ---------------- A2. 推荐曝光的落点 ----------------

def penetrated(g: Graph, adopters: list[int], frac: float = 0.5) -> int:
    counts = [0] * N_COMM
    for v in adopters:
        counts[g.comm[v]] += 1
    return sum(1 for c in counts if c >= frac * COMM_SIZE)


def targeting(seed: int, kind: str, n_graphs: int = 3, runs_per_graph: int = 15,
              r_explore: float = 0.5, q: float = 0.3, a: float = 0.9) -> dict[str, float]:
    """推演 A2：关掉跨社群弱连接（只剩推荐曝光能跨圈），比较 random 与 clustered 落点
    下的平均渗透社群数与平均覆盖。clustered 的目标社群固定为种子社群的下一个社群。"""
    rng = random.Random(seed)
    res: dict[str, list[tuple[int, int]]] = {"random": [], "clustered": []}
    for _ in range(n_graphs):
        g = make_graph(rng, p_cross=0.0)
        for _ in range(runs_per_graph):
            seed_comm = rng.randrange(N_COMM)
            for mode in ("random", "clustered"):
                sub = random.Random(rng.random())
                target = 1 if mode == "clustered" else None
                c = run_cascade(g, sub, kind, q=q, a=a, r_explore=r_explore,
                                target_comm=target, seed_comm=seed_comm)
                res[mode].append((penetrated(g, c.adopters_in_order), c.final_size))
    return {f"{m}_pen": statistics.mean(p for p, _ in v) for m, v in res.items()} | \
           {f"{m}_cov": statistics.mean(s for _, s in v) / (N_COMM * COMM_SIZE) for m, v in res.items()}


# ---------------- B. 跨平台溢出的归因 ----------------

@dataclass
class SpillParams:
    n_songs: int = 4000
    mu: float = 0.0          # 外部需求冲击 log D ~ N(mu, sigma)
    sigma: float = 1.0
    viral_thr: float = 2.5   # 平台 A 上的热度超过该值记为"爆"
    chart_thr: float = 3.0   # 外部需求超过该值记为"上榜"
    noise: float = 0.35      # 两边各自的独立噪声（对数尺度）
    lag_a: tuple[float, float] = (0.0, 4.0)     # 冲击后平台 A 爆红的时滞（天）
    lag_chart: tuple[float, float] = (5.0, 20.0)  # 冲击后外部上榜的时滞（天）


def spillover(seed: int, beta: float, p: SpillParams | None = None) -> dict[str, float]:
    """推演 B：beta 为平台 A 爆红使外部需求（对数尺度）增加的量。随机一半歌曲不在平台 A 上
    （holdout），它们不可能在平台 A 爆。返回三种读法。"""
    p = p or SpillParams()
    rng = random.Random(seed)
    rows = []
    for _ in range(p.n_songs):
        logd = rng.gauss(p.mu, p.sigma)
        available = rng.random() < 0.5
        heat_a = logd + rng.gauss(0, p.noise)
        viral = available and math.exp(heat_a) > p.viral_thr
        t_viral = rng.uniform(*p.lag_a) if viral else None
        ext = logd + rng.gauss(0, p.noise) + (beta if viral else 0.0)
        chart = math.exp(ext) > p.chart_thr
        t_chart = rng.uniform(*p.lag_chart) if chart else None
        rows.append((available, viral, chart, t_viral, t_chart))
    # 平台报告的读法只看平台上有的歌：上榜歌曲中先在平台 A 爆的比例
    charted = [r for r in rows if r[2] and r[0]]
    viral_first = sum(1 for r in charted if r[1] and r[3] < r[4]) / max(1, len(charted))
    av = [r for r in rows if r[0]]
    viral = [r for r in av if r[1]]
    not_viral = [r for r in av if not r[1]]
    held = [r for r in rows if not r[0]]

    def rate(rs):
        return sum(1 for r in rs if r[2]) / max(1, len(rs))

    return {
        "viral_first": viral_first,
        "naive_gap": rate(viral) - rate(not_viral),
        "holdout_gap": rate(av) - rate(held),
        "chart_rate": rate(rows),
        "n_charted": float(len(charted)),
    }


# ---------------- B2. 估计量的选择 ----------------

def estimand_example(seed: int, n: int = 5000, head_frac: float = 0.1,
                     head_effect: float = -0.10, tail_effect: float = 0.02) -> dict[str, float]:
    """推演 B2：流量 ~ 对数正态（重尾）；撤出平台 A 后，头部 head_frac 的歌流量按设定下降
    head_effect，其余按设定上升 tail_effect。返回不加权对数均值变化与按流量加权的比例变化。
    两者符号相反由设定直接决定，只用来说明报告时必须写明估计量。"""
    rng = random.Random(seed)
    base = sorted((math.exp(rng.gauss(0, 2.0)) for _ in range(n)), reverse=True)
    k = int(n * head_frac)
    after = [b * (1 + (head_effect if i < k else tail_effect)) for i, b in enumerate(base)]
    log_mean = statistics.mean(math.log(a) - math.log(b) for a, b in zip(after, base))
    weighted = sum(after) / sum(base) - 1
    head_share = sum(base[:k]) / sum(base)
    return {"unweighted_log": log_mean, "weighted_prop": weighted, "head_share": head_share}


def summarize(seeds=(1, 2, 3, 4)) -> dict:
    out: dict[str, list] = {}
    for s in seeds:
        out.setdefault("A_r0", []).append(predictability(s, r_explore=0.0))
        out.setdefault("A_r01", []).append(predictability(s, r_explore=0.1))
        out.setdefault("A_r05", []).append(predictability(s, r_explore=0.5))
        out.setdefault("A2_simple", []).append(targeting(s, "simple"))
        out.setdefault("A2_complex", []).append(targeting(s, "complex"))
        out.setdefault("B_beta0", []).append(spillover(s, 0.0))
        out.setdefault("B_beta03", []).append(spillover(s, 0.3))
        out.setdefault("B2", []).append(estimand_example(s))
    return out


if __name__ == "__main__":
    res = summarize()
    for k, runs in res.items():
        print(k)
        keys = runs[0].keys()
        for key in keys:
            vals = [r[key] for r in runs]
            print(f"  {key:>18}: {min(vals):.3f} – {max(vals):.3f}")
