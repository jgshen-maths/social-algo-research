"""WO-10 仿真：互动工程与评论区运营，只用标准库。

全部是机制推演，评论条数、基线比例、感染强度、回复率、弹性都是示意值，
不是对 TikTok / Instagram 真实数值的估计。

A. 评论区的路径依赖与早期处理（假设 H1；对应 Cheng 等 2017 的"前面的帖子影响后面的帖子"与 Matias 2019 的规则置顶）
   每条视频的评论区依次进来 N_COMMENTS 位评论者。每位评论者只看到排在最前面的 K_VISIBLE 条评论
   （假设：早到的评论一直排在前面，这是简化，不是对两平台评论排序的描述）。
   评论者发出不友善评论的概率 = BASE ×（1 + GAMMA × 可见评论中不友善的占比）。
   GAMMA 是"感染强度"：GAMMA = 0 表示前面的评论不影响后面的人。
   比较三种做法：
     none     不做任何处理；
     pin      创作者置顶一条写明讨论规则的评论，按 Matias 的方向把 BASE 乘以 PIN_FACTOR；
     early    创作者只在最早的 EARLY_WINDOW 条评论里，把不友善评论以概率 HIDE_P 隐藏（不进入可见列表）；
              之后的评论不再处理。
   只看"之后没有被处理的评论"（第 EARLY_WINDOW + 1 条起）中的不友善占比。
   只报告形状：GAMMA > 0 时，只处理最早一段评论也会降低之后的不友善占比；GAMMA = 0 时这一作用消失，
   因此"早期处理降低后续不友善占比"可以用来检验感染是否存在。降低的幅度由 GAMMA 与 HIDE_P 决定，不是发现。

B. 回复会把"总评论数"抬得比"去重评论人数"多（估计口径；对应 Proserpio 与 Zervas、Chevalier 等"回复带动更多评价"的方向）
   每条视频有 V 次观看，非创作者评论者人数 ~ 泊松(V × RATE)。处理组创作者回复其中比例 REPLY_R 的评论，
   每条回复以概率 BACK_Q 引出被回复者的再回复；回复带来的"新评论人数"作用为对数尺度 TAU_UNIQUE。
   比较三种计数的组间对数差：总评论数（含创作者自己的回复与来回）、去掉创作者自己的回复、
   去重的非创作者评论人数。只报告形状：前两种口径会把差值抬高，抬高部分来自创作者自己的回复与来回对话。

C. 评论 / 点赞比随规模变化，直接比较会被规模混淆（估计口径；对应 Knox 2026 两平台评论随点赞的弹性小于 1）
   每条视频 log(点赞) = MU + TAU_LIKE × 处理 + 噪声；
   log(评论) = A + ELASTICITY × log(点赞) + TAU_COMMENT × 处理 + 噪声。
   处理同时提高点赞（覆盖更广）与评论倾向。比较三种估计：
     ratio     log(评论 / 点赞) 的组间差 = TAU_COMMENT −（1 − ELASTICITY）× TAU_LIKE（期望值）
     total     log(评论) 的组间差（总作用）= TAU_COMMENT + ELASTICITY × TAU_LIKE
     residual  在 log(评论) 对 log(点赞) 的回归里控制点赞后的处理系数（直接作用，约等于 TAU_COMMENT）
   只报告形状：处理提高覆盖时，评论 / 点赞比的组间差会偏小，甚至与评论倾向的真实方向相反；
   弹性在两平台不同（Knox：Instagram 约 0.48，TikTok 约 0.76），评论 / 点赞比不能跨平台直接比较。
"""
from __future__ import annotations

import math
import random
import statistics

# ---------------- A. 路径依赖与早期处理 ----------------

N_COMMENTS = 120      # 每条视频的评论者人数（示意值）
K_VISIBLE = 10        # 每位评论者看到的排在最前面的评论条数（示意值）
BASE = 0.08           # 没有不友善可见评论时，发出不友善评论的概率（示意值）
GAMMA = 1.5           # 感染强度（示意值；Cheng 等观察到首帖被标记时后续被标记比例约为 1.8 倍）
PIN_FACTOR = 0.82     # 置顶规则对 BASE 的乘数（示意值；按 Matias 的守规比例 52.5% → 60.9% 推算不守规比例约降为 0.82 倍）
EARLY_WINDOW = 20     # 创作者处理的最早评论条数（示意值）
HIDE_P = 0.8          # 早期窗口内不友善评论被隐藏的概率（示意值）


def simulate_section(rng: random.Random, mode: str, gamma: float = GAMMA,
                     n: int = N_COMMENTS, k: int = K_VISIBLE) -> float:
    """返回第 EARLY_WINDOW + 1 条起（未被处理的评论）中的不友善占比。"""
    base = BASE * (PIN_FACTOR if mode == "pin" else 1.0)
    visible: list[int] = []        # 排在最前面、仍然可见的评论（1 = 不友善）
    later_toxic = 0
    later_total = 0
    for i in range(n):
        share = (sum(visible) / len(visible)) if visible else 0.0
        p = min(1.0, base * (1.0 + gamma * share))
        toxic = 1 if rng.random() < p else 0
        hidden = mode == "early" and i < EARLY_WINDOW and toxic == 1 and rng.random() < HIDE_P
        if i >= EARLY_WINDOW:
            later_total += 1
            later_toxic += toxic
        if not hidden and len(visible) < k:
            visible.append(toxic)
    return later_toxic / later_total


def later_toxic_mean(seed: int, mode: str, gamma: float = GAMMA, n_videos: int = 2000) -> float:
    rng = random.Random(seed)
    return statistics.fmean(simulate_section(rng, mode, gamma) for _ in range(n_videos))


# ---------------- B. 回复与计数口径 ----------------

VIEWS = 5000          # 每条视频的观看数（示意值）
RATE = 0.004          # 每次观看的非创作者评论者人数（示意值）
REPLY_R = 0.6         # 处理组创作者回复的评论比例（示意值）
BACK_Q = 0.3          # 一条回复引出被回复者再回复的概率（示意值）
TAU_UNIQUE = 0.10     # 回复对去重评论人数的真实作用（对数尺度，示意值）


def _poisson(rng: random.Random, lam: float) -> int:
    if lam > 50:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    l_exp, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= l_exp:
            return k
        k += 1


def _binom(rng: random.Random, n: int, p: float) -> int:
    return sum(1 for _ in range(n) if rng.random() < p)


def reply_counts(rng: random.Random, treated: bool) -> tuple[int, int, int]:
    """返回 (总评论数, 去掉创作者回复后的评论数, 去重非创作者评论人数)。"""
    lam = VIEWS * RATE * (math.exp(TAU_UNIQUE) if treated else 1.0)
    unique = _poisson(rng, lam)
    creator_replies = _binom(rng, unique, REPLY_R) if treated else 0
    back = _binom(rng, creator_replies, BACK_Q)
    non_creator = unique + back
    total = non_creator + creator_replies
    return total, non_creator, unique


def reply_estimates(seed: int, n_videos: int = 400) -> dict[str, float]:
    rng = random.Random(seed)
    out: dict[str, list[list[float]]] = {"total": [[], []], "non_creator": [[], []], "unique": [[], []]}
    for g in (0, 1):
        for _ in range(n_videos):
            t, nc, u = reply_counts(rng, bool(g))
            out["total"][g].append(math.log(t + 1))
            out["non_creator"][g].append(math.log(nc + 1))
            out["unique"][g].append(math.log(u + 1))
    return {k: statistics.fmean(v[1]) - statistics.fmean(v[0]) for k, v in out.items()}


# ---------------- C. 评论 / 点赞比与规模 ----------------

MU = 7.0              # log(点赞) 的均值（示意值，约 1,100 个点赞）
SD_LIKE = 1.2
A_COMMENT = -2.0
SD_COMMENT = 0.5
TAU_LIKE = 0.5        # 处理对 log(点赞) 的作用（示意值）
TAU_COMMENT = 0.15    # 处理对评论倾向的直接作用（示意值）
ELASTICITY_IG = 0.48  # Knox 2026 Dataset A 的 Instagram 斜率（取整）
ELASTICITY_TT = 0.76  # Knox 2026 Dataset A 的 TikTok 斜率（取整）


def _ols_two(y: list[float], x1: list[float], x2: list[float]) -> tuple[float, float]:
    """y = a + b1·x1 + b2·x2 的最小二乘系数 (b1, b2)。"""
    n = len(y)
    m1, m2, my = statistics.fmean(x1), statistics.fmean(x2), statistics.fmean(y)
    s11 = sum((a - m1) ** 2 for a in x1)
    s22 = sum((b - m2) ** 2 for b in x2)
    s12 = sum((a - m1) * (b - m2) for a, b in zip(x1, x2))
    s1y = sum((a - m1) * (c - my) for a, c in zip(x1, y))
    s2y = sum((b - m2) * (c - my) for b, c in zip(x2, y))
    det = s11 * s22 - s12 * s12
    assert n > 3 and det > 0
    b1 = (s22 * s1y - s12 * s2y) / det
    b2 = (s11 * s2y - s12 * s1y) / det
    return b1, b2


def ratio_estimates(seed: int, elasticity: float, tau_like: float = TAU_LIKE,
                    tau_comment: float = TAU_COMMENT, n_videos: int = 2000) -> dict[str, float]:
    rng = random.Random(seed)
    treat: list[float] = []
    log_like: list[float] = []
    log_com: list[float] = []
    for i in range(n_videos):
        t = float(i % 2)
        ll = MU + tau_like * t + rng.gauss(0, SD_LIKE)
        lc = A_COMMENT + elasticity * ll + tau_comment * t + rng.gauss(0, SD_COMMENT)
        treat.append(t)
        log_like.append(ll)
        log_com.append(lc)

    def diff(vals: list[float]) -> float:
        g1 = [v for v, t in zip(vals, treat) if t == 1.0]
        g0 = [v for v, t in zip(vals, treat) if t == 0.0]
        return statistics.fmean(g1) - statistics.fmean(g0)

    ratio = diff([c - lk for c, lk in zip(log_com, log_like)])
    total = diff(log_com)
    residual, _ = _ols_two(log_com, treat, log_like)
    return {"ratio": ratio, "total": total, "residual": residual}


def main() -> None:
    seeds = (1, 2, 3, 4)
    print("A. 未处理评论中的不友善占比（4 个种子）")
    for gamma in (GAMMA, 0.0):
        for mode in ("none", "pin", "early"):
            vals = [later_toxic_mean(s, mode, gamma) for s in seeds]
            print(f"  gamma={gamma:.1f} {mode:5s}: {min(vals):.4f}–{max(vals):.4f}")
    print("B. 回复处理的组间对数差（真实去重人数作用 = %.2f）" % TAU_UNIQUE)
    res = [reply_estimates(s) for s in seeds]
    for key in ("total", "non_creator", "unique"):
        vals = [r[key] for r in res]
        print(f"  {key:11s}: {min(vals):.3f}–{max(vals):.3f}")
    print("C. 评论 / 点赞比（直接作用 = %.2f，点赞作用 = %.2f）" % (TAU_COMMENT, TAU_LIKE))
    for name, el in (("Instagram", ELASTICITY_IG), ("TikTok", ELASTICITY_TT)):
        rs = [ratio_estimates(s, el) for s in seeds]
        for key in ("ratio", "total", "residual"):
            vals = [r[key] for r in rs]
            print(f"  {name:9s} {key:8s}: {min(vals):.3f}–{max(vals):.3f}")


if __name__ == "__main__":
    main()
