"""WO-03 仿真：互动信号的"真实杠杆率"四个机制推演（假设 H1–H4）。

全部是机制推演，参数为示意值，不是对 TikTok / Instagram 生产参数的估计。只用标准库。

本单把一个信号 k 的"杠杆率"定义为干预意义上的边际作用：
    只改变信号 k（其他条件不变）时，后续分发（log 播放或期望播放）的变化量。
创作者手上通常只有横截面相关：不同视频的信号率与播放量之间的关系。四个推演说明二者为什么会分开：

A. 混杂（H1）：所有信号都随内容的潜在吸引力 a 一起变动。即使平台价值模型给某个信号的权重为 0，
   它的观测率与播放量之间也会有明显正相关；把其他观测信号放进多元回归能缩小但不能消除这个假相关，
   因为有限样本下观测率只是 a 的含噪代理。
B. 阈值附近的局部杠杆（H2，承接 WO-02 的分批试投）：同样提高单次曝光互动概率 δ，
   在阈值附近带来的期望播放增量远大于远离阈值处；对全部内容做线性回归得到的是平均斜率，
   会低估阈值附近的边际作用、高估远离阈值处的边际作用。
C. 时长偏差（H3）：完播率随时长下降、绝对观看时长随时长上升；跨时长直接比较完播率或平均观看时长，
   排序会被时长扭曲；按时长分桶后取桶内分位数，能恢复按吸引力的排序（Zhan 等 D2Q 的思路，简化版）。
D. 诱导信号的净杠杆（H4）：用号召（CTA）只抬高某个信号时，若同时抬高了负反馈（跳过、不感兴趣），
   净作用 = w_target·Δp_target − w_neg·Δp_neg；负反馈权重远大于正向信号权重时，盈亏平衡点很低。
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 通用小工具
# ---------------------------------------------------------------------------


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def pearson(xs: list[float], ys: list[float]) -> float:
    if len(xs) != len(ys) or len(xs) < 3:
        raise ValueError("pearson 需要等长且至少 3 个点")
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return 0.0
    return sxy / math.sqrt(sxx * syy)


def ranks(xs: list[float]) -> list[float]:
    """平均秩（处理并列）。"""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for t in range(i, j + 1):
            r[order[t]] = avg
        i = j + 1
    return r


def spearman(xs: list[float], ys: list[float]) -> float:
    return pearson(ranks(xs), ranks(ys))


def standardize(xs: list[float]) -> list[float]:
    m = statistics.fmean(xs)
    s = statistics.pstdev(xs)
    if s == 0:
        return [0.0 for _ in xs]
    return [(x - m) / s for x in xs]


def ols(X: list[list[float]], y: list[float]) -> list[float]:
    """带截距的最小二乘，用正规方程 + 高斯消元。返回 [截距, b1, b2, ...]。"""
    n = len(y)
    if n == 0 or any(len(row) != len(X[0]) for row in X):
        raise ValueError("X 行长度不一致或为空")
    Z = [[1.0] + list(row) for row in X]
    p = len(Z[0])
    A = [[sum(Z[i][r] * Z[i][c] for i in range(n)) for c in range(p)] for r in range(p)]
    b = [sum(Z[i][r] * y[i] for i in range(n)) for r in range(p)]
    # 高斯消元（部分主元）
    for col in range(p):
        piv = max(range(col, p), key=lambda r: abs(A[r][col]))
        if abs(A[piv][col]) < 1e-12:
            raise ValueError("设计矩阵奇异")
        A[col], A[piv] = A[piv], A[col]
        b[col], b[piv] = b[piv], b[col]
        for r in range(col + 1, p):
            f = A[r][col] / A[col][col]
            for c in range(col, p):
                A[r][c] -= f * A[col][c]
            b[r] -= f * b[col]
    beta = [0.0] * p
    for r in range(p - 1, -1, -1):
        beta[r] = (b[r] - sum(A[r][c] * beta[c] for c in range(r + 1, p))) / A[r][r]
    return beta


# ---------------------------------------------------------------------------
# A. 混杂：横截面相关 ≠ 干预杠杆
# ---------------------------------------------------------------------------

SIGNALS = ("complete", "like", "comment", "share")


@dataclass(frozen=True)
class ValueModelConfig:
    # 每个信号的单次曝光概率 = sigmoid(截距 + 吸引力系数·a + 可分享性系数·s)
    intercept: dict = field(default_factory=lambda: {"complete": -1.0, "like": -3.0, "comment": -4.5, "share": -5.0})
    appeal_coef: dict = field(default_factory=lambda: {"complete": 1.0, "like": 0.8, "comment": 0.8, "share": 0.6})
    share_coef: float = 0.8          # 只作用于 share 的独立题材因素 s
    # 平台价值模型权重（示意）。comment 设为 0：用来检验"零权重信号也会显得有杠杆"。
    weights: dict = field(default_factory=lambda: {"complete": 1.0, "like": 4.0, "comment": 0.0, "share": 20.0})
    kappa: float = 4.0               # log 播放 = 常数 + kappa·V + 噪声
    noise_sd: float = 0.3            # 分发中与信号无关的随机性
    first_batch: int = 500           # 创作者据以计算观测率的早期曝光数

    def validate(self) -> None:
        for d in (self.intercept, self.appeal_coef, self.weights):
            if set(d) != set(SIGNALS):
                raise ValueError("intercept / appeal_coef / weights 必须恰好覆盖四个信号")
        if self.first_batch < 1 or self.noise_sd < 0:
            raise ValueError("first_batch >= 1 且 noise_sd >= 0")


def true_probs(a: float, s: float, cfg: ValueModelConfig) -> dict[str, float]:
    out = {}
    for k in SIGNALS:
        z = cfg.intercept[k] + cfg.appeal_coef[k] * a + (cfg.share_coef * s if k == "share" else 0.0)
        out[k] = sigmoid(z)
    return out


def value_score(p: dict[str, float], cfg: ValueModelConfig) -> float:
    return sum(cfg.weights[k] * p[k] for k in SIGNALS)


def interventional_leverage(signal: str, cfg: ValueModelConfig) -> float:
    """只把信号 signal 的单次曝光概率提高 1 个单位概率时，log 播放的变化（线性价值模型下为常数）。"""
    if signal not in SIGNALS:
        raise ValueError(f"未知信号 {signal}")
    return cfg.kappa * cfg.weights[signal]


def simulate_catalog(n_videos: int, cfg: ValueModelConfig, seed: int | None = None) -> list[dict]:
    """生成一个账号的视频目录：真实概率、早期观测率与 log 播放。"""
    cfg.validate()
    rng = random.Random(seed)
    rows = []
    for _ in range(n_videos):
        a, s = rng.gauss(0, 1), rng.gauss(0, 1)
        p = true_probs(a, s, cfg)
        obs = {k: rng.binomialvariate(cfg.first_batch, p[k]) / cfg.first_batch for k in SIGNALS}
        log_reach = 8.0 + cfg.kappa * value_score(p, cfg) + rng.gauss(0, cfg.noise_sd)
        rows.append({"a": a, "s": s, "p": p, "obs": obs, "log_reach": log_reach})
    return rows


def confounding_report(n_videos: int = 1500, cfg: ValueModelConfig | None = None, seed: int = 3) -> dict:
    """比较：观测率与 log 播放的单变量相关、多元回归（标准化）系数、真实干预杠杆。"""
    cfg = cfg or ValueModelConfig()
    rows = simulate_catalog(n_videos, cfg, seed)
    y = [r["log_reach"] for r in rows]
    ys = standardize(y)
    cols = {k: standardize([r["obs"][k] for r in rows]) for k in SIGNALS}
    uni = {k: pearson(cols[k], ys) for k in SIGNALS}
    beta = ols([[cols[k][i] for k in SIGNALS] for i in range(len(rows))], ys)
    multi = {k: beta[j + 1] for j, k in enumerate(SIGNALS)}
    return {
        "univariate_corr": uni,
        "multivariate_std_coef": multi,
        "interventional_leverage": {k: interventional_leverage(k, cfg) for k in SIGNALS},
    }


# ---------------------------------------------------------------------------
# B. 分批试投下的阈值局部杠杆（与 WO-02 同一结构：首批 n0，每关扩大 g 倍，共 K 关，阈值 tau）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StagedConfig:
    first_batch: int = 200
    growth: float = 4.0
    n_stages: int = 5
    threshold: float = 0.05

    def validate(self) -> None:
        if self.first_batch < 1 or self.n_stages < 1 or self.growth < 1:
            raise ValueError("first_batch、n_stages >= 1，growth >= 1")
        if not 0 < self.threshold < 1:
            raise ValueError("threshold 必须在 (0, 1) 内")


def binom_sf(n: int, q: float, k_min: int) -> float:
    """P(X >= k_min)，X ~ Binomial(n, q)。n <= 2000 精确求和（对数空间），更大用带连续性校正的正态近似。"""
    if k_min <= 0:
        return 1.0
    if k_min > n:
        return 0.0
    if q <= 0:
        return 0.0
    if q >= 1:
        return 1.0
    if n <= 2000:
        lq, l1q = math.log(q), math.log1p(-q)
        total = 0.0
        for k in range(k_min, n + 1):
            lp = math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * lq + (n - k) * l1q
            total += math.exp(lp)
        return min(1.0, total)
    mu, sd = n * q, math.sqrt(n * q * (1 - q))
    z = (k_min - 0.5 - mu) / sd
    return 0.5 * math.erfc(z / math.sqrt(2))


def expected_reach(q: float, cfg: StagedConfig) -> float:
    """真实单次曝光互动概率为 q 时的期望总曝光数（精确，按关累乘通过概率）。"""
    cfg.validate()
    if not 0 <= q <= 1:
        raise ValueError("q 必须在 [0, 1] 内")
    total, alive, batch = 0.0, 1.0, float(cfg.first_batch)
    for _ in range(cfg.n_stages):
        n = int(round(batch))
        total += alive * n
        k_min = math.ceil(cfg.threshold * n - 1e-12)
        alive *= binom_sf(n, q, k_min)
        batch *= cfg.growth
    return total


def marginal_leverage_curve(qs: list[float], delta: float, cfg: StagedConfig) -> list[tuple[float, float]]:
    """每个基线 q 上，把 q 提高 delta 带来的期望曝光增量（除以 delta，得到边际杠杆）。"""
    if delta <= 0:
        raise ValueError("delta 必须 > 0")
    return [(q, (expected_reach(min(1.0, q + delta), cfg) - expected_reach(q, cfg)) / delta) for q in qs]


def linear_slope_over_range(qs: list[float], cfg: StagedConfig) -> float:
    """对一批均匀分布在 qs 上的内容，用"期望曝光 ~ q"的线性回归得到的平均斜率。"""
    ys = [expected_reach(q, cfg) for q in qs]
    return ols([[q] for q in qs], ys)[1]


# ---------------------------------------------------------------------------
# C. 时长偏差：完播率与观看时长都被视频时长扭曲
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DurationConfig:
    durations: tuple = (10.0, 30.0, 60.0, 120.0)   # 秒
    base_mean_watch: float = 20.0                  # 吸引力 a=0 时单个观看者"愿意看"的平均秒数
    appeal_coef: float = 0.7                       # 愿意看的时长 ~ Exp(均值 = base·exp(coef·a))
    viewers: int = 300

    def validate(self) -> None:
        if not self.durations or any(d <= 0 for d in self.durations):
            raise ValueError("durations 必须为正")
        if self.base_mean_watch <= 0 or self.viewers < 1:
            raise ValueError("base_mean_watch > 0 且 viewers >= 1")


def simulate_duration_catalog(n_videos: int, cfg: DurationConfig, seed: int | None = None) -> list[dict]:
    """时长与吸引力独立分配；每条视频由 viewers 个观看者给出观测完播率与平均观看秒数。"""
    cfg.validate()
    rng = random.Random(seed)
    rows = []
    for _ in range(n_videos):
        a = rng.gauss(0, 1)
        d = rng.choice(cfg.durations)
        mean_w = cfg.base_mean_watch * math.exp(cfg.appeal_coef * a)
        watches = [min(d, rng.expovariate(1.0 / mean_w)) for _ in range(cfg.viewers)]
        rows.append({
            "a": a,
            "duration": d,
            "completion": sum(w >= d for w in watches) / cfg.viewers,
            "avg_watch": statistics.fmean(watches),
        })
    return rows


def within_bucket_percentile(rows: list[dict], key: str) -> list[float]:
    """把指标换成同一时长桶内的分位（0–1），桶之间才可比。"""
    out = [0.0] * len(rows)
    buckets: dict[float, list[int]] = {}
    for i, r in enumerate(rows):
        buckets.setdefault(r["duration"], []).append(i)
    for idx in buckets.values():
        vals = [rows[i][key] for i in idx]
        rk = ranks(vals)
        m = len(idx)
        for j, i in enumerate(idx):
            out[i] = (rk[j] - 0.5) / m
    return out


def duration_bias_report(n_videos: int = 800, cfg: DurationConfig | None = None, seed: int = 5) -> dict:
    cfg = cfg or DurationConfig()
    rows = simulate_duration_catalog(n_videos, cfg, seed)
    a = [r["a"] for r in rows]
    dur = [r["duration"] for r in rows]
    comp = [r["completion"] for r in rows]
    watch = [r["avg_watch"] for r in rows]
    return {
        "spearman_appeal_raw_completion": spearman(a, comp),
        "spearman_appeal_raw_avg_watch": spearman(a, watch),
        "spearman_appeal_bucket_completion": spearman(a, within_bucket_percentile(rows, "completion")),
        "spearman_duration_raw_completion": spearman(dur, comp),
        "spearman_duration_raw_avg_watch": spearman(dur, watch),
    }


# ---------------------------------------------------------------------------
# D. 诱导信号的净杠杆
# ---------------------------------------------------------------------------


def net_score_change(dp_target: float, w_target: float, dp_neg: float, w_neg: float) -> float:
    """号召只抬高目标信号 dp_target，同时抬高负反馈 dp_neg 时，价值分的净变化（w_neg 取正数，表示扣分幅度）。"""
    if w_target < 0 or w_neg < 0:
        raise ValueError("w_target 与 w_neg 都按非负幅度输入")
    return w_target * dp_target - w_neg * dp_neg


def breakeven_neg_ratio(w_target: float, w_neg: float) -> float:
    """净变化为 0 时，每增加 1 单位目标信号最多能容忍多少单位负反馈：w_target / w_neg。"""
    if w_neg <= 0:
        return math.inf
    if w_target < 0:
        raise ValueError("w_target 必须非负")
    return w_target / w_neg


def induced_reach_change(q_base: float, dq_target: float, dq_neg_equiv: float, cfg: StagedConfig) -> float:
    """在分批试投模型里，把诱导效果折算为有效互动概率的净变化 dq_target - dq_neg_equiv，返回期望曝光变化。"""
    q_new = min(1.0, max(0.0, q_base + dq_target - dq_neg_equiv))
    return expected_reach(q_new, cfg) - expected_reach(q_base, cfg)


def main() -> None:  # pragma: no cover - 手动运行时打印报告引用的数字
    rep = confounding_report()
    print("A 单变量相关:", {k: round(v, 2) for k, v in rep["univariate_corr"].items()})
    print("A 多元标准化系数:", {k: round(v, 2) for k, v in rep["multivariate_std_coef"].items()})
    print("A 干预杠杆:", rep["interventional_leverage"])
    cfg = StagedConfig()
    qs = [round(0.02 + 0.0025 * i, 4) for i in range(33)]
    curve = marginal_leverage_curve(qs, 0.0025, cfg)
    peak = max(curve, key=lambda t: t[1])
    print("B 峰值边际杠杆 q=%.4f 值=%.0f" % peak)
    for q in (0.03, 0.045, 0.05, 0.055, 0.07, 0.09):
        print("  q=%.3f 边际=%.0f 期望曝光=%.0f" % (q, marginal_leverage_curve([q], 0.0025, cfg)[0][1], expected_reach(q, cfg)))
    print("B 线性平均斜率:", round(linear_slope_over_range(qs, cfg)))
    print("C:", {k: round(v, 2) for k, v in duration_bias_report().items()})
    print("D 盈亏平衡比 (w=1 vs 5):", breakeven_neg_ratio(1, 5))
    for q in (0.03, 0.048):
        print("D 诱导 +0.004 于 q=%.3f: %.0f" % (q, induced_reach_change(q, 0.004, 0.0, cfg)))


if __name__ == "__main__":  # pragma: no cover
    main()
