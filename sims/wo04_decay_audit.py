"""WO-04 仿真：流量衰减形状、回归均值与外部审计功效（假设 H1、H2、H4）。

全部是机制与统计推演，参数为示意值，不是对 TikTok / Instagram 生产参数的估计。只用标准库。

A. 分段衰减（H1）：沿用 WO-02/03 的分批试投结构（首批 200、每关 4 倍、5 关、阈值 0.05）。
   每一关在一段时间内投放完，投完后按观测互动率决定是否进入下一关。单条视频的小时播放序列
   = 推荐分批投放 + 粉丝侧指数衰减 + 搜索与主页的长尾。未通过某一关时，推荐投放立即停止，
   播放速率出现断崖；对这种序列硬拟合单一幂律，残差在断崖处有一次很大的"超额下降"。
   对照组是平滑幂律序列（Crane 与 Sornette 式松弛），超额下降很小。
B. 回归均值（H2）：账号的播放分布完全不变（独立同分布的对数正态），挑出"爆款"后看接下来 10 条，
   相对爆款会大幅下降，相对爆款前的基线却基本不变。S-03 的判定规则（爆款后 20 条 ÷ 爆款前 30 条
   剔除前 10% 的中位数之比，bootstrap 区间上限 < 1 才判定下降）在没有真实变化时几乎不误报；
   真实下降一半时能否检出取决于账号播放的离散程度 σ（对数标准差）：σ≈0.6 时多数能检出，σ≈1.0 时多数检不出。
C. 审计功效（H4）：两组审计账号，每个账号的目标内容占比有账号级随机效应。固定总观看数时，
   "多账号、少视频"的检验功效高于"少账号、多视频"；有效样本量由账号数主导（设计效应）。
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def poisson(rng: random.Random, lam: float) -> int:
    """泊松抽样：小均值用 Knuth 法，大均值用正态近似。"""
    if lam <= 0:
        return 0
    if lam < 30:
        limit, k, p = math.exp(-lam), 0, 1.0
        while True:
            p *= rng.random()
            if p <= limit:
                return k
            k += 1
    return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))


def binomial(rng: random.Random, n: int, p: float) -> int:
    """二项抽样：小 n 逐个抽，大 n 用正态近似。"""
    p = min(max(p, 0.0), 1.0)
    if n <= 0:
        return 0
    if n < 200:
        return sum(1 for _ in range(n) if rng.random() < p)
    mu, sd = n * p, math.sqrt(n * p * (1 - p))
    return min(n, max(0, int(round(rng.gauss(mu, sd)))))


def ols(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """一元最小二乘，返回 (截距, 斜率)。"""
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    b = sxy / sxx if sxx > 0 else 0.0
    return my - b * mx, b


def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(xs: list[float], ys: list[float]) -> float:
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den > 0 else 0.0


def t_crit_975(df: int) -> float:
    """Student t 的 0.975 分位数（Hill 型展开近似，df >= 3 时误差 < 0.01）。"""
    z = 1.959963984540054
    d = float(df)
    return z + (z ** 3 + z) / (4 * d) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * d * d)


# ---------------------------------------------------------------------------
# A. 分段衰减（H1）
# ---------------------------------------------------------------------------


@dataclass
class LifecycleConfig:
    first_batch: int = 200        # 第一关投放人数（与 WO-02/03 一致）
    growth: int = 4               # 每关扩大倍数
    levels: int = 5               # 关数
    threshold: float = 0.05       # 进入下一关的观测互动率门槛
    first_window_h: float = 4.0   # 第一关投放时长（小时），之后每关翻倍
    followers_views: float = 300  # 粉丝侧总播放（期望）
    followers_tau_h: float = 10.0 # 粉丝侧指数衰减时间常数
    tail_rate: float = 3.0        # 搜索与主页长尾在 t=0 附近的小时速率
    horizon_h: int = 336          # 观察 14 天


def gated_lifecycle(p_true: float, cfg: LifecycleConfig, rng: random.Random) -> dict:
    """生成一条视频的小时播放序列。

    返回 hourly（长度 horizon_h 的列表）、levels_passed（通过的关数）、
    rec_end_h（推荐投放停止的小时）、rec_views（推荐带来的播放）。
    """
    rate = [0.0] * cfg.horizon_h
    t0 = 0.0
    passed = 0
    rec_views = 0
    window = cfg.first_window_h
    batch = cfg.first_batch
    for level in range(cfg.levels):
        start, end = t0, t0 + window
        per_hour = batch / window
        h = int(start)
        while h < min(end, cfg.horizon_h):
            lo, hi = max(start, h), min(end, h + 1)
            rate[h] += per_hour * max(0.0, hi - lo)
            h += 1
        rec_views += batch
        t0 = end
        engaged = binomial(rng, batch, p_true)
        if level == cfg.levels - 1 or engaged / batch < cfg.threshold:
            if engaged / batch >= cfg.threshold:
                passed += 1
            break
        passed += 1
        batch *= cfg.growth
        window *= 2
    rec_end = t0
    for h in range(cfg.horizon_h):
        mid = h + 0.5
        rate[h] += (cfg.followers_views / cfg.followers_tau_h) * math.exp(-mid / cfg.followers_tau_h)
        rate[h] += cfg.tail_rate / (1.0 + mid / 24.0)
    hourly = [poisson(rng, lam) for lam in rate]
    return {"hourly": hourly, "levels_passed": passed, "rec_end_h": rec_end, "rec_views": rec_views}


def smooth_lifecycle(total: float, theta: float, t0_h: float, horizon_h: int,
                     rng: random.Random) -> list[int]:
    """平滑幂律松弛：速率 ∝ (t + t0)^-(1+θ)，按 total 归一（Crane 与 Sornette 的外生次临界形状）。"""
    w = [(h + 0.5 + t0_h) ** (-(1.0 + theta)) for h in range(horizon_h)]
    s = sum(w)
    return [poisson(rng, total * x / s) for x in w]


def windowed(hourly: list[int], width: int = 6) -> list[tuple[float, float]]:
    """按 width 小时分窗，返回 (窗中点小时, 窗内每小时平均播放)。"""
    out = []
    for i in range(0, len(hourly) - width + 1, width):
        seg = hourly[i:i + width]
        out.append((i + width / 2.0, sum(seg) / width))
    return out


def cliff_index(hourly: list[int], width: int = 6, min_share: float = 0.02) -> tuple[float, float]:
    """断崖指标：先对 log(速率) ~ log(时间) 拟合单一幂律，
    再找相邻两窗之间"超出幂律预期的下降"的最大值（自然对数单位）。

    只考虑速率不低于峰值窗 min_share 的窗口，避免在零星长尾上算出噪声。
    返回 (最大超额下降, 发生位置的窗边界小时)。
    """
    wins = [(t, r) for t, r in windowed(hourly, width) if r > 0]
    if len(wins) < 4:
        return 0.0, float("nan")
    peak = max(r for _, r in wins)
    xs = [math.log(t) for t, _ in wins]
    ys = [math.log(r) for _, r in wins]
    _, slope = ols(xs, ys)
    best, where = 0.0, float("nan")
    for (t1, r1), (t2, r2), x1, x2 in zip(wins, wins[1:], xs, xs[1:]):
        if r1 < min_share * peak:
            continue
        excess = (math.log(r1) - math.log(r2)) + slope * (x2 - x1)
        if excess > best:
            best, where = excess, (t1 + t2) / 2.0
    return best, where


def lifecycle_catalog(n: int, cfg: LifecycleConfig, seed: int = 4) -> list[dict]:
    """一批视频：真实互动率在阈值两侧均匀分布，记录通过关数与断崖时点。"""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        p = rng.uniform(0.02, 0.09)
        res = gated_lifecycle(p, cfg, rng)
        ci, where = cliff_index(res["hourly"])
        out.append({"p": p, "levels_passed": res["levels_passed"], "rec_end_h": res["rec_end_h"],
                    "cliff": ci, "cliff_at_h": where, "total": sum(res["hourly"])})
    return out


def share_within(hourly: list[int], hours: int) -> float:
    total = sum(hourly)
    return sum(hourly[:hours]) / total if total else 0.0


# ---------------------------------------------------------------------------
# B. 回归均值（H2）
# ---------------------------------------------------------------------------


def stationary_account(n_posts: int, mu: float, sigma: float, rng: random.Random,
                       drop_after: int | None = None, drop_log: float = 0.0) -> list[float]:
    """账号逐条 7 天播放（对数正态）；drop_after 之后可加入真实下降 drop_log（对数单位）。"""
    out = []
    for i in range(n_posts):
        m = mu + (drop_log if drop_after is not None and i > drop_after else 0.0)
        out.append(math.exp(rng.gauss(m, sigma)))
    return out


def baseline_excluding_top(prev: list[float], top_share: float = 0.10) -> list[float]:
    k = int(math.floor(len(prev) * top_share))
    return sorted(prev)[: len(prev) - k] if k > 0 else list(prev)


def decline_test(base: list[float], after: list[float], rng: random.Random,
                 reps: int = 300, cut: float = 1.0) -> tuple[bool, float, float]:
    """S-03 判定：比值 = median(after) / median(base)，两组各自有放回重抽样得 95% 区间；
    区间上限 < cut（默认 1，即区间整体低于基线）才判定"真实下降"。
    基线剔除了前 10%，中位数略偏低，判定因此偏保守。返回 (是否判定下降, 区间下限, 区间上限)。"""
    ratios = []
    for _ in range(reps):
        a = [after[rng.randrange(len(after))] for _ in after]
        b = [base[rng.randrange(len(base))] for _ in base]
        ratios.append(statistics.median(a) / statistics.median(b))
    ratios.sort()
    lo = ratios[int(0.025 * reps)]
    hi = ratios[min(reps - 1, int(0.975 * reps))]
    return hi < cut, lo, hi


def regression_to_mean_report(n_accounts: int = 60, n_posts: int = 160, sigma: float = 1.0,
                              hit_quantile: float = 0.95, true_drop_log: float = 0.0,
                              seed: int = 44, reps: int = 300, n_base: int = 30,
                              n_after: int = 20) -> dict:
    """对每个账号取第一条满足"前有 n_base 条、后有 n_after 条、播放在账号前 5%"的爆款，计算三个量。"""
    rng = random.Random(seed)
    vs_hit, vs_base, flagged, used = [], [], 0, 0
    for _ in range(n_accounts):
        # 先找爆款位置，再在其后施加真实下降（若有）
        views = stationary_account(n_posts, 8.0, sigma, rng)
        cut = sorted(views)[int(hit_quantile * len(views))]
        hit_idx = next((i for i in range(n_base, n_posts - n_after) if views[i] >= cut), None)
        if hit_idx is None:
            continue
        if true_drop_log:
            for i in range(hit_idx + 1, n_posts):
                views[i] *= math.exp(true_drop_log)
        prev = views[hit_idx - n_base:hit_idx]
        after = views[hit_idx + 1:hit_idx + 1 + n_after]
        base = baseline_excluding_top(prev)
        vs_hit.append(statistics.median(after) / views[hit_idx])
        vs_base.append(statistics.median(after) / statistics.median(base))
        is_decline, _, _ = decline_test(base, after, rng, reps=reps)
        flagged += int(is_decline)
        used += 1
    return {
        "accounts_used": used,
        "mean_after_over_hit": statistics.fmean(vs_hit),
        "median_after_over_base": statistics.median(vs_base),
        "flag_rate": flagged / used if used else float("nan"),
    }


# ---------------------------------------------------------------------------
# C. 审计功效（H4）
# ---------------------------------------------------------------------------


def audit_power(bots_per_group: int, videos_per_bot: int, p0: float = 0.30, delta: float = 0.05,
                sd_between: float = 0.08, reps: int = 400, seed: int = 404) -> float:
    """两组审计账号比较"目标内容占比"。每个账号占比 = p0 (+delta) + 账号随机效应，
    观看 videos_per_bot 条后得到账号级比例；对账号级比例做 Welch t 检验（双侧 0.05）。"""
    rng = random.Random(seed)
    hits = 0
    n = bots_per_group
    crit = t_crit_975(2 * n - 2)
    for _ in range(reps):
        groups = []
        for g in (0, 1):
            props = []
            for _ in range(n):
                pi = min(0.99, max(0.01, p0 + g * delta + rng.gauss(0.0, sd_between)))
                props.append(binomial(rng, videos_per_bot, pi) / videos_per_bot)
            groups.append(props)
        m0, m1 = statistics.fmean(groups[0]), statistics.fmean(groups[1])
        v0, v1 = statistics.variance(groups[0]), statistics.variance(groups[1])
        se = math.sqrt(v0 / n + v1 / n)
        if se > 0 and abs(m1 - m0) / se > crit:
            hits += 1
    return hits / reps


def design_effect(videos_per_bot: int, p: float, sd_between: float) -> float:
    """账号级聚类的设计效应 1 + (m-1)·ICC，ICC = σ_b² / (σ_b² + p(1-p))。"""
    icc = sd_between ** 2 / (sd_between ** 2 + p * (1 - p))
    return 1.0 + (videos_per_bot - 1) * icc


def effective_sample(bots: int, videos_per_bot: int, p: float, sd_between: float) -> float:
    return bots * videos_per_bot / design_effect(videos_per_bot, p, sd_between)


if __name__ == "__main__":  # pragma: no cover - 手动查看用
    cfg = LifecycleConfig()
    cat = lifecycle_catalog(200, cfg)
    print("A spearman(p, levels) =", round(spearman([c["p"] for c in cat], [c["levels_passed"] for c in cat]), 3))
    print("A median cliff (passed>=2) =", round(statistics.median(c["cliff"] for c in cat if c["levels_passed"] >= 2), 2))
    print("B null:", regression_to_mean_report())
    print("B drop s=0.6:", regression_to_mean_report(sigma=0.6, true_drop_log=math.log(0.5)))
    print("B drop s=1.0:", regression_to_mean_report(sigma=1.0, true_drop_log=math.log(0.5)))
    for n, m in ((10, 1000), (20, 500), (40, 250), (80, 125)):
        print("C", n, m, audit_power(n, m), round(effective_sample(n, m, 0.3, 0.08), 1))
