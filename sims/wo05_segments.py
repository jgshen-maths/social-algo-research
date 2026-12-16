"""WO-05 仿真：四维六类人群判定规则的稳定性与"按互动计数"的构成偏差（假设 H3、H5）。

全部是统计推演，人群参数为示意值，不是对 TikTok / Instagram 真实用户分布的估计。只用标准库。

判定规则与 contracts/SEGMENT_ENUM.yaml 一致（按优先级，命中即停，单位均为每 28 天）：
  1. SEG-CREATOR    发布公开内容 >= 1 条
  2. SEG-CONVERSER  评论 >= 4 条
  3. SEG-SHARER     发送/分享 >= 4 次
  4. SEG-SEEKER     站内搜索 >= 8 次
  5. SEG-LOYALIST   来自已关注账号的观看占比 >= 30%
  6. SEG-DRIFTER    以上都不满足
窗口不是 28 天时，计数门槛按天数等比例换算（例如 7 天窗的评论门槛为 1 条）。

A. 复测一致性（H3）：同一批人在两个互不重叠、等长的观察窗内各分一次类，计算两次分类的一致率
   与 Cohen's kappa，并与"按真实速率分类"比较准确率。观察窗越短，计数噪声越大，处在门槛附近的人
   越容易在两类之间跳动。
B. 门槛敏感度：把全部门槛同时上调或下调 25%，看各类占比变化多少，用于判断哪一类的占比由门槛
   位置决定（S-01 的校准对象）。
C. 按互动计数的构成偏差（H5）：评论区里"评论条数"的人群构成、"去重评论者"的人群构成，与
   "全部观看者"的人群构成相比，会高估高频互动人群。按评论条数统计时偏差最大，按去重作者统计时
   减小但不消失；用每位评论者被观察到的概率做逆概率加权（IPW）可以基本还原。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

SEGMENT_ORDER = (
    "SEG-CREATOR",
    "SEG-CONVERSER",
    "SEG-SHARER",
    "SEG-SEEKER",
    "SEG-LOYALIST",
    "SEG-DRIFTER",
)

# 每 28 天的门槛（与 SEGMENT_ENUM.yaml 一致）
THRESHOLDS_28D = {
    "posts": 1.0,
    "comments": 4.0,
    "shares": 4.0,
    "searches": 8.0,
    "follow_share": 0.30,
}

# ---------------------------------------------------------------------------
# 小工具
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


def lognormal_from_median(rng: random.Random, median: float, sigma: float) -> float:
    return median * math.exp(rng.gauss(0.0, sigma))


# ---------------------------------------------------------------------------
# 人群与判定
# ---------------------------------------------------------------------------


@dataclass
class User:
    views_per_day: float
    post_rate: float      # 每天发布条数
    comment_rate: float   # 每天评论条数
    share_rate: float     # 每天发送/分享次数
    search_rate: float    # 每天搜索次数
    follow_frac: float    # 观看中来自已关注账号的比例


@dataclass
class PopulationConfig:
    n: int = 3000
    views_median: float = 90.0
    views_sigma: float = 0.8
    poster_frac: float = 0.5          # 有发布可能的人的比例（其余从不发布）
    post_median: float = 0.03         # 每天
    post_sigma: float = 1.2
    comment_median: float = 0.05
    comment_sigma: float = 1.5
    share_median: float = 0.06
    share_sigma: float = 1.3
    search_median: float = 0.12
    search_sigma: float = 1.3
    follow_alpha: float = 1.2         # follow_frac ~ Beta(alpha, beta)
    follow_beta: float = 8.0


def make_population(cfg: PopulationConfig, seed: int = 0) -> list[User]:
    rng = random.Random(seed)
    users = []
    for _ in range(cfg.n):
        posts = (lognormal_from_median(rng, cfg.post_median, cfg.post_sigma)
                 if rng.random() < cfg.poster_frac else 0.0)
        users.append(User(
            views_per_day=lognormal_from_median(rng, cfg.views_median, cfg.views_sigma),
            post_rate=posts,
            comment_rate=lognormal_from_median(rng, cfg.comment_median, cfg.comment_sigma),
            share_rate=lognormal_from_median(rng, cfg.share_median, cfg.share_sigma),
            search_rate=lognormal_from_median(rng, cfg.search_median, cfg.search_sigma),
            follow_frac=rng.betavariate(cfg.follow_alpha, cfg.follow_beta),
        ))
    return users


def classify_counts(days: float, posts: float, comments: float, shares: float,
                    searches: float, follow_share: float, scale: float = 1.0) -> str:
    """按优先级判定。计数门槛按窗口天数等比例换算；scale 同时缩放全部门槛（敏感度分析用）。"""
    f = days / 28.0
    t = THRESHOLDS_28D
    if posts >= max(t["posts"] * f * scale, 1e-9):
        return "SEG-CREATOR"
    if comments >= t["comments"] * f * scale:
        return "SEG-CONVERSER"
    if shares >= t["shares"] * f * scale:
        return "SEG-SHARER"
    if searches >= t["searches"] * f * scale:
        return "SEG-SEEKER"
    if follow_share >= min(t["follow_share"] * scale, 1.0):
        return "SEG-LOYALIST"
    return "SEG-DRIFTER"


def true_segment(u: User, scale: float = 1.0) -> str:
    """按真实速率（无限长观察窗）判定。"""
    return classify_counts(28.0, u.post_rate * 28, u.comment_rate * 28, u.share_rate * 28,
                           u.search_rate * 28, u.follow_frac, scale)


@dataclass
class WindowObs:
    posts: int
    comments: int
    shares: int
    searches: int
    views: int
    follow_views: int

    @property
    def follow_share(self) -> float:
        return self.follow_views / self.views if self.views else 0.0


def observe(u: User, days: float, rng: random.Random) -> WindowObs:
    views = poisson(rng, u.views_per_day * days)
    return WindowObs(
        posts=poisson(rng, u.post_rate * days),
        comments=poisson(rng, u.comment_rate * days),
        shares=poisson(rng, u.share_rate * days),
        searches=poisson(rng, u.search_rate * days),
        views=views,
        follow_views=binomial(rng, views, u.follow_frac),
    )


def classify_obs(o: WindowObs, days: float, scale: float = 1.0) -> str:
    return classify_counts(days, o.posts, o.comments, o.shares, o.searches, o.follow_share, scale)


def shares_of(labels: list[str]) -> dict[str, float]:
    n = len(labels)
    return {s: (labels.count(s) / n if n else 0.0) for s in SEGMENT_ORDER}


def cohen_kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    pa, pb = shares_of(a), shares_of(b)
    pe = sum(pa[s] * pb[s] for s in SEGMENT_ORDER)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


# ---------------------------------------------------------------------------
# A. 复测一致性
# ---------------------------------------------------------------------------


def test_retest(users: list[User], days: float, seed: int = 1) -> dict[str, float]:
    rng = random.Random(seed)
    first, second, truth = [], [], []
    for u in users:
        first.append(classify_obs(observe(u, days, rng), days))
        second.append(classify_obs(observe(u, days, rng), days))
        truth.append(true_segment(u))
    agree = sum(1 for x, y in zip(first, second) if x == y) / len(users)
    acc = sum(1 for x, y in zip(first, truth) if x == y) / len(users)
    share_tv = total_variation(shares_of(first), shares_of(truth))
    return {"days": days, "agreement": agree, "kappa": cohen_kappa(first, second), "accuracy": acc,
            "share_tv": share_tv}


def retest_curve(users: list[User], windows=(7, 14, 28, 56), seed: int = 1) -> list[dict[str, float]]:
    return [test_retest(users, w, seed + i) for i, w in enumerate(windows)]


# ---------------------------------------------------------------------------
# B. 门槛敏感度
# ---------------------------------------------------------------------------


def threshold_sensitivity(users: list[User], delta: float = 0.25) -> dict[str, dict[str, float]]:
    """全部门槛同时乘以 (1-delta)、1、(1+delta) 时，按真实速率判定的各类占比。"""
    out = {}
    for name, scale in (("low", 1 - delta), ("base", 1.0), ("high", 1 + delta)):
        out[name] = shares_of([true_segment(u, scale) for u in users])
    return out


def max_share_swing(sens: dict[str, dict[str, float]]) -> dict[str, float]:
    """每类占比在上下调门槛时的最大绝对变化（百分点，0–1 表示）。"""
    return {s: max(abs(sens["low"][s] - sens["base"][s]), abs(sens["high"][s] - sens["base"][s]))
            for s in SEGMENT_ORDER}


# ---------------------------------------------------------------------------
# C. 按互动计数的构成偏差
# ---------------------------------------------------------------------------


def comment_composition(users: list[User], days: float = 28.0, seed: int = 2) -> dict[str, dict[str, float]]:
    """比较四种口径的人群构成：
    viewers   每位观看者计 1（真实受众构成，按真实速率判定）
    comments  每条评论计 1（评论区按条数）
    authors   每位至少评论 1 条的人计 1（去重作者）
    ipw       去重作者按 1 / P(该人在窗口内至少评论 1 条) 加权（P 用真实评论速率，作为理想上限）
    """
    rng = random.Random(seed)
    viewers = {s: 0.0 for s in SEGMENT_ORDER}
    comments = {s: 0.0 for s in SEGMENT_ORDER}
    authors = {s: 0.0 for s in SEGMENT_ORDER}
    ipw = {s: 0.0 for s in SEGMENT_ORDER}
    for u in users:
        seg = true_segment(u)
        viewers[seg] += 1
        c = poisson(rng, u.comment_rate * days)
        comments[seg] += c
        if c > 0:
            authors[seg] += 1
            p_obs = 1 - math.exp(-u.comment_rate * days)
            ipw[seg] += 1 / max(p_obs, 1e-6)

    def norm(d: dict[str, float]) -> dict[str, float]:
        tot = sum(d.values())
        return {k: (v / tot if tot else 0.0) for k, v in d.items()}

    return {"viewers": norm(viewers), "comments": norm(comments),
            "authors": norm(authors), "ipw": norm(ipw)}


def overrepresentation(comp: dict[str, dict[str, float]], segment: str, basis: str) -> float:
    """某一口径下某类占比 ÷ 真实受众占比。"""
    v = comp["viewers"][segment]
    return comp[basis][segment] / v if v else float("inf")


def top_share(users: list[User], q: float = 0.10, days: float = 28.0, seed: int = 3) -> float:
    """评论最多的前 q 比例用户贡献的评论占比。"""
    rng = random.Random(seed)
    counts = sorted((poisson(rng, u.comment_rate * days) for u in users), reverse=True)
    total = sum(counts)
    k = max(1, int(round(q * len(counts))))
    return sum(counts[:k]) / total if total else 0.0


def total_variation(p: dict[str, float], q: dict[str, float]) -> float:
    return 0.5 * sum(abs(p[s] - q[s]) for s in SEGMENT_ORDER)


# ---------------------------------------------------------------------------
# 命令行演示
# ---------------------------------------------------------------------------


def main() -> None:
    users = make_population(PopulationConfig(), seed=0)
    base = shares_of([true_segment(u) for u in users])
    print("真实速率下各类占比：", {k: round(v, 3) for k, v in base.items()})
    print("\nA. 复测一致性（窗口天数、一致率、kappa、对真实分类的准确率）")
    for r in retest_curve(users):
        print(f"  {int(r['days']):>3} 天  一致率 {r['agreement']:.3f}  kappa {r['kappa']:.3f}  "
              f"准确率 {r['accuracy']:.3f}  占比总变差 {r['share_tv']:.3f}")
    print("\nB. 门槛上下调 25% 时各类占比最大变化（百分点）")
    for s, v in max_share_swing(threshold_sensitivity(users)).items():
        print(f"  {s:<14} {100 * v:5.1f}")
    comp = comment_composition(users)
    print("\nC. 人群构成：真实受众 / 评论条数 / 去重作者 / IPW")
    for s in SEGMENT_ORDER:
        print(f"  {s:<14} {comp['viewers'][s]:.3f} {comp['comments'][s]:.3f} "
              f"{comp['authors'][s]:.3f} {comp['ipw'][s]:.3f}")
    for basis in ("comments", "authors", "ipw"):
        print(f"  SEG-CONVERSER 高估倍数（{basis}）：{overrepresentation(comp, 'SEG-CONVERSER', basis):.2f}"
              f"  总变差距离：{total_variation(comp[basis], comp['viewers']):.3f}")
    print(f"  评论最多的 10% 用户贡献评论占比：{top_share(users):.3f}")


if __name__ == "__main__":
    main()
