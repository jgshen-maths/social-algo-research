"""WO-06 仿真：分众排斥信号的"批次构成"偏差与分层估计所需样本量（假设 H2、H3）。

全部是统计推演，跳过概率与批次构成范围都是示意值，不是对 TikTok / Instagram 真实数值的估计。
只用标准库。

背景：创作者后台看到的早期排斥信号（如 Instagram 的跳过率：前 3 秒内跳过的观看占比，
C-WO06-14）是"这一批观看者"各人群跳过概率按人数加权的平均。同一条内容，如果第一批观看者里
目标人群多，聚合跳过率就低；目标人群少，聚合跳过率就高。

A. 批次构成翻转（H2）：两条视频 A、B，A 在每一类人群里的跳过概率都低于 B（A 在每一类里都更好），
   但两条视频第一批观看者中目标人群的占比各自随机。比较"按聚合跳过率排序"与"按人群分层后用
   同一套参考权重重新加权（直接标准化）"两种做法把 A、B 排反的比例。
B. 分层估计所需样本量（H3）：要在一类人群内区分两个跳过概率（例如 0.35 与 0.45），双侧
   alpha = 0.05、功效 0.8 时每组需要多少次观看；据此判断单条视频能否做分层判断，还是必须跨多条
   视频汇总。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

Z_ALPHA_2 = 1.959963984540054  # 双侧 0.05
Z_BETA_80 = 0.8416212335729143  # 功效 0.8


@dataclass(frozen=True)
class Video:
    """两类人群的跳过概率：target 为内容瞄准的人群，other 为其余观看者。"""

    p_target: float
    p_other: float

    def skip_rate(self, target_share: float) -> float:
        """给定批次中目标人群占比时的期望聚合跳过率（人数加权平均）。"""
        return target_share * self.p_target + (1.0 - target_share) * self.p_other


# 示意设定：A 在两类人群里都比 B 低 5 个百分点（A 在每一类里都更好）
VIDEO_A = Video(p_target=0.30, p_other=0.60)
VIDEO_B = Video(p_target=0.35, p_other=0.65)


def binom(rng: random.Random, n: int, p: float) -> int:
    """二项抽样（小 n 逐次伯努利，够用且只依赖标准库）。"""
    return sum(1 for _ in range(n) if rng.random() < p)


@dataclass
class BatchResult:
    n_target: int
    k_target: int
    n_other: int
    k_other: int

    @property
    def aggregate(self) -> float:
        n = self.n_target + self.n_other
        return (self.k_target + self.k_other) / n if n else float("nan")

    def standardized(self, ref_target_share: float) -> float:
        """直接标准化：各层跳过率按同一套参考人群权重加权。某层为空时退回聚合值。"""
        if self.n_target == 0 or self.n_other == 0:
            return self.aggregate
        pt = self.k_target / self.n_target
        po = self.k_other / self.n_other
        return ref_target_share * pt + (1.0 - ref_target_share) * po


def draw_batch(rng: random.Random, video: Video, n: int, target_share: float) -> BatchResult:
    n_t = binom(rng, n, target_share)
    n_o = n - n_t
    return BatchResult(n_t, binom(rng, n_t, video.p_target), n_o, binom(rng, n_o, video.p_other))


def flip_rates(
    n: int = 400,
    share_lo: float = 0.2,
    share_hi: float = 0.8,
    ref_share: float = 0.5,
    trials: int = 2000,
    seed: int = 0,
    a: Video = VIDEO_A,
    b: Video = VIDEO_B,
) -> dict[str, float]:
    """A、B 各抽一个首批（大小 n，目标人群占比在 [share_lo, share_hi] 内均匀随机），
    返回按聚合跳过率与按分层标准化跳过率把 A 判得比 B 差（A 的跳过率更高）的比例。"""
    rng = random.Random(seed)
    agg_flip = std_flip = 0
    for _ in range(trials):
        sa = rng.uniform(share_lo, share_hi)
        sb = rng.uniform(share_lo, share_hi)
        ra = draw_batch(rng, a, n, sa)
        rb = draw_batch(rng, b, n, sb)
        if ra.aggregate > rb.aggregate:
            agg_flip += 1
        if ra.standardized(ref_share) > rb.standardized(ref_share):
            std_flip += 1
    return {"aggregate": agg_flip / trials, "standardized": std_flip / trials}


def expected_aggregate_range(video: Video, share_lo: float, share_hi: float) -> tuple[float, float]:
    """目标人群占比在给定范围内变化时，期望聚合跳过率的范围（不含抽样噪声）。"""
    vals = (video.skip_rate(share_lo), video.skip_rate(share_hi))
    return min(vals), max(vals)


def mix_swing_vs_content_gap(
    a: Video = VIDEO_A, b: Video = VIDEO_B, share_lo: float = 0.2, share_hi: float = 0.8
) -> tuple[float, float]:
    """返回（批次构成引起的聚合跳过率摆幅，同一构成下两条视频的内容差距）。"""
    lo, hi = expected_aggregate_range(a, share_lo, share_hi)
    swing = hi - lo
    gap = b.skip_rate(0.5) - a.skip_rate(0.5)
    return swing, gap


def n_per_group(p1: float, p2: float, z_a: float = Z_ALPHA_2, z_b: float = Z_BETA_80) -> int:
    """两比例比较（双侧）每组所需样本量，正态近似公式。"""
    if not (0 < p1 < 1 and 0 < p2 < 1) or p1 == p2:
        raise ValueError("需要 0<p<1 且 p1 != p2")
    pbar = (p1 + p2) / 2
    num = (z_a * math.sqrt(2 * pbar * (1 - pbar)) + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p1 - p2) ** 2)


def empirical_power(p1: float, p2: float, n: int, trials: int = 2000, seed: int = 0) -> float:
    """用双比例 z 检验的蒙特卡洛功效，校验 n_per_group 的公式。"""
    rng = random.Random(seed)
    hits = 0
    for _ in range(trials):
        k1, k2 = binom(rng, n, p1), binom(rng, n, p2)
        pp = (k1 + k2) / (2 * n)
        se = math.sqrt(max(pp * (1 - pp) * 2 / n, 1e-12))
        if abs(k1 / n - k2 / n) / se > Z_ALPHA_2:
            hits += 1
    return hits / trials


def videos_needed(views_per_video_in_segment: int, n_required: int) -> int:
    """单条视频在某类人群中只有这么多观看时，需要汇总多少条视频才够一组的样本量。"""
    if views_per_video_in_segment <= 0:
        raise ValueError("每条视频的分层观看数必须为正")
    return math.ceil(n_required / views_per_video_in_segment)


def main() -> None:
    swing, gap = mix_swing_vs_content_gap()
    print("A. 批次构成翻转（目标人群占比 20%–80% 均匀随机，首批 400 次观看）")
    print(f"   批次构成引起的期望聚合跳过率摆幅 = {swing:.3f}，同一构成下的内容差距 = {gap:.3f}")
    for seed in range(4):
        r = flip_rates(seed=seed)
        print(f"   seed={seed}: 聚合口径排反 {r['aggregate']:.3f}，分层标准化排反 {r['standardized']:.3f}")
    for lo, hi in ((0.45, 0.55), (0.35, 0.65), (0.2, 0.8)):
        r = flip_rates(share_lo=lo, share_hi=hi, seed=0)
        print(f"   占比范围 {lo:.2f}–{hi:.2f}: 聚合排反 {r['aggregate']:.3f}，分层排反 {r['standardized']:.3f}")
    print("B. 分层估计所需样本量（双侧 0.05，功效 0.8）")
    for p1, p2 in ((0.35, 0.45), (0.30, 0.35), (0.50, 0.60)):
        n = n_per_group(p1, p2)
        print(f"   {p1:.2f} vs {p2:.2f}: 每组 {n} 次观看；模拟功效 {empirical_power(p1, p2, n):.2f}")
    print(f"   每条视频目标人群约 100 次观看时，0.35 vs 0.45 需汇总 {videos_needed(100, n_per_group(0.35, 0.45))} 条")


if __name__ == "__main__":
    main()
