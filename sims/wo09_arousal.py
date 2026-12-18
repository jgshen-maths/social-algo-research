"""WO-09 仿真：情绪唤醒与说服边界，只用标准库。

全部是机制推演，批次规模、分享率、负反馈率、权重、噪声都是示意值，
不是对 TikTok / Instagram 真实数值的估计。

A. 对立措辞的净杠杆随受众构成翻转（假设 H1；把 WO-03 的净杠杆 C-WO03-17 与 WO-06 的批次构成 C-WO06-17 合到一起）
   同一条内容有两种措辞：中性措辞与指向对立群体的措辞（hostile）。
   观看者分"本圈层"与"对立或圈外"两类。按 Rathje 等与 Solovev 等的方向设定：
     hostile 提高本圈层的分享率，降低圈外的分享率，提高圈外的负反馈率（跳过、不感兴趣）。
   排序打分 = W_SHARE·分享率 − W_NEG·负反馈率（权重为假设值）。
   分批试投：每一批的观看者里本圈层占比随批次递减（越往后越远离核心圈），
   一批的观测打分高于"中性措辞在这一批的期望打分"才进入下一批。
   比较两种措辞到达每一批的概率。盈亏平衡的本圈层占比由参数直接决定，只报告形状：
   本圈层占比高的早期批次 hostile 更容易过，圈外占比高的后期批次更容易被截停。
B. 观察性估计为什么能差一个数量级（假设 H2；对应 Biswas 等 2.3% 与 Solovev 等数十个百分点的差别）
   话题争议度 c 同时提高措辞的情绪强度 e 与每次观看的互动率；平台按每次观看互动率放大观看数
   （观看数是中介）。每单位情绪强度对每次观看互动率的真实作用为 BETA（对数尺度）。
   比较四种估计：
     naive      全部视频上 log(总互动) 对 e 回归（不控制话题、不控制观看数）
     topic      加入话题争议度 c
     per_view   再加入 log(观看数)
     ab         同一内容两个措辞版本随机分给观看者（只差 1 单位情绪强度），比较每次观看互动率
   naive 与 topic 包含"平台放大"这一路径，per_view 与 ab 只估计每次观看的作用。
   放大倍数由设定决定，只报告"控制什么会改变数量级"这一形状。
C. 创作者按后台数字追逐措辞会怎样漂移（假设 H3；对应 Brady 等 2021 的社会反馈强化）
   创作者每发一条以概率 p 用激愤措辞，按该条互动相对近期均值的高低调整 p（类强化学习更新）。
   单条视频的互动噪声很大（对数尺度标准差 1）。比较三种真实优势 DELTA（激愤措辞的平均互动优势）：
   正、零、负；再比较"决策规则"：每组至少 30 条、差值的 95% 区间不含 0 才调整一次。
   只报告形状：追逐噪声的创作者即使 DELTA = 0 也会四散漂移，决策规则把误调比例压到约 5% 以内。
"""
from __future__ import annotations

import math
import random
import statistics

# ---------------- A. 净杠杆 × 受众构成 ----------------

BATCHES = (200, 1000, 5000, 25000)        # 分批试投的批次规模（示意值）
IN_SHARE = (0.85, 0.60, 0.35, 0.20)        # 每批观看者中本圈层的占比，越往后越远离核心圈（示意值）
W_SHARE = 1.0                              # 分享的打分权重（假设值）
W_NEG = 0.1                                # 负反馈的打分权重（假设值）

# 每次观看的事件概率：(本圈层分享, 圈外分享, 本圈层负反馈, 圈外负反馈)
NEUTRAL = (0.020, 0.020, 0.10, 0.15)
HOSTILE = (0.032, 0.012, 0.10, 0.23)


def expected_score(rates: tuple[float, float, float, float], p_in: float) -> float:
    s_in, s_out, n_in, n_out = rates
    share = p_in * s_in + (1 - p_in) * s_out
    neg = p_in * n_in + (1 - p_in) * n_out
    return W_SHARE * share - W_NEG * neg


def break_even_in_share(neutral=NEUTRAL, hostile=HOSTILE) -> float:
    """hostile 与中性期望打分相等时的本圈层占比（由参数直接决定，只作前提检查）。"""
    d_in = W_SHARE * (hostile[0] - neutral[0]) - W_NEG * (hostile[2] - neutral[2])
    d_out = W_SHARE * (hostile[1] - neutral[1]) - W_NEG * (hostile[3] - neutral[3])
    # p·d_in + (1 − p)·d_out = 0
    return d_out / (d_out - d_in)


def _binom(rng: random.Random, n: int, p: float) -> int:
    if n * p * (1 - p) > 25:                      # 正态近似，避免大批次逐个抽样
        x = round(rng.gauss(n * p, math.sqrt(n * p * (1 - p))))
        return min(n, max(0, x))
    return sum(1 for _ in range(n) if rng.random() < p)


def observed_score(rng: random.Random, rates, n: int, p_in: float) -> float:
    n_in = _binom(rng, n, p_in)
    n_out = n - n_in
    s_in, s_out, g_in, g_out = rates
    shares = _binom(rng, n_in, s_in) + _binom(rng, n_out, s_out)
    negs = _binom(rng, n_in, g_in) + _binom(rng, n_out, g_out)
    return (W_SHARE * shares - W_NEG * negs) / n


def reach_profile(seed: int, rates, n_items: int = 2000,
                  batches=BATCHES, in_share=IN_SHARE) -> list[float]:
    """返回到达第 1..K 批的比例（第 1 批人人都有；到达第 k+1 批 = 前 k 批都通过）。"""
    rng = random.Random(seed)
    reached = [0] * len(batches)
    for _ in range(n_items):
        for k, (n, p_in) in enumerate(zip(batches, in_share)):
            reached[k] += 1
            cut = expected_score(NEUTRAL, p_in)
            if observed_score(rng, rates, n, p_in) <= cut:
                break
    return [r / n_items for r in reached]


def pass_rates(seed: int, rates, n_items: int = 2000,
               batches=BATCHES, in_share=IN_SHARE) -> list[float]:
    """每一批单独看：给定到达这一批，通过的比例。"""
    rng = random.Random(seed)
    out = []
    for n, p_in in zip(batches, in_share):
        cut = expected_score(NEUTRAL, p_in)
        ok = sum(1 for _ in range(n_items) if observed_score(rng, rates, n, p_in) > cut)
        out.append(ok / n_items)
    return out


# ---------------- 小工具：最小二乘 ----------------

def ols(X: list[list[float]], y: list[float]) -> list[float]:
    """带截距的最小二乘；X 每行不含截距列。返回 [截距, b1, b2, ...]。"""
    rows = [[1.0] + list(r) for r in X]
    k = len(rows[0])
    xtx = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    xty = [sum(r[i] * yy for r, yy in zip(rows, y)) for i in range(k)]
    # 高斯消元
    a = [row[:] + [b] for row, b in zip(xtx, xty)]
    for col in range(k):
        piv = max(range(col, k), key=lambda r: abs(a[r][col]))
        a[col], a[piv] = a[piv], a[col]
        if abs(a[col][col]) < 1e-12:
            raise ValueError("奇异矩阵")
        for r in range(k):
            if r != col:
                f = a[r][col] / a[col][col]
                for c in range(col, k + 1):
                    a[r][c] -= f * a[col][c]
    return [a[i][k] / a[i][i] for i in range(k)]


# ---------------- B. 观察性估计的口径 ----------------

BETA = 0.03          # 每单位情绪强度对每次观看互动率的真实作用（对数尺度，约 3%，示意值）
C_TO_E = 0.6         # 话题争议度对措辞情绪强度的作用（示意值）
C_TO_R = 0.6         # 话题争议度对每次观看互动率的作用（示意值）
AMPLIFY = 2.0        # 平台按每次观看互动率放大观看数的弹性（示意值）


def simulate_videos(seed: int, n: int = 3000) -> list[dict]:
    rng = random.Random(seed)
    vids = []
    for _ in range(n):
        c = rng.gauss(0, 1)
        e = C_TO_E * c + rng.gauss(0, 1)
        log_r = -3.0 + C_TO_R * c + BETA * e + rng.gauss(0, 0.3)
        log_v = 8.0 + AMPLIFY * (log_r + 3.0) + rng.gauss(0, 1.0)
        log_i = log_v + log_r + rng.gauss(0, 0.2)        # 总互动 = 观看数 × 每次观看互动率 × 噪声
        vids.append({"c": c, "e": e, "log_v": log_v, "log_i": log_i})
    return vids


def estimates(seed: int, n: int = 3000, ab_pairs: int = 400, ab_views: int = 20000) -> dict[str, float]:
    vids = simulate_videos(seed, n)
    y = [v["log_i"] for v in vids]
    naive = ols([[v["e"]] for v in vids], y)[1]
    topic = ols([[v["e"], v["c"]] for v in vids], y)[1]
    per_view = ols([[v["e"], v["c"], v["log_v"]] for v in vids], y)[1]
    # 同一内容两个措辞版本，观看者随机分到两版（每版观看数相同），差 1 单位情绪强度
    rng = random.Random(seed + 10_000)
    diffs = []
    for _ in range(ab_pairs):
        c = rng.gauss(0, 1)
        base = math.exp(-3.0 + C_TO_R * c + rng.gauss(0, 0.3))
        r0, r1 = base, base * math.exp(BETA)
        k0 = _binom(rng, ab_views, min(r0, 1.0))
        k1 = _binom(rng, ab_views, min(r1, 1.0))
        diffs.append(math.log((k1 + 0.5) / (k0 + 0.5)))
    return {"naive": naive, "topic": topic, "per_view": per_view, "ab": statistics.fmean(diffs)}


# ---------------- C. 创作者追逐后台数字 ----------------

NOISE_SD = 1.0       # 单条视频互动的对数尺度噪声（示意值）


def chase_noise(seed: int, delta: float, n_creators: int = 400, posts: int = 120,
                p0: float = 0.2, eta: float = 0.05, window: int = 10) -> list[float]:
    """每发一条按 (y − 近 window 条均值) 的符号与大小调整 p，返回每个创作者最终的 p。"""
    rng = random.Random(seed)
    finals = []
    for _ in range(n_creators):
        p = p0
        recent: list[float] = []
        for _ in range(posts):
            outrage = rng.random() < p
            y = delta * outrage + rng.gauss(0, NOISE_SD)
            base = statistics.fmean(recent) if recent else 0.0
            adv = y - base
            p += eta * adv * (1 if outrage else -1)
            p = min(0.95, max(0.05, p))
            recent.append(y)
            if len(recent) > window:
                recent.pop(0)
        finals.append(p)
    return finals


def decision_rule(seed: int, delta: float, n_creators: int = 400, posts: int = 120,
                  p_test: float = 0.5, min_per_arm: int = 30) -> list[float]:
    """先按 p_test 随机分组；每组 >= min_per_arm 条后检验一次差值，95% 区间不含 0 才改用优势一方（p 设为 0.8 或 0.2），否则保持 p0。"""
    rng = random.Random(seed)
    finals = []
    p0 = 0.2
    for _ in range(n_creators):
        a: list[float] = []
        b: list[float] = []
        decided = p0
        for _ in range(posts):
            outrage = rng.random() < p_test
            y = delta * outrage + rng.gauss(0, NOISE_SD)
            (a if outrage else b).append(y)
            if len(a) >= min_per_arm and len(b) >= min_per_arm:
                diff = statistics.fmean(a) - statistics.fmean(b)
                se = math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))
                if diff - 1.96 * se > 0:
                    decided = 0.8
                elif diff + 1.96 * se < 0:
                    decided = 0.05
                else:
                    decided = p0
                break
        finals.append(decided)
    return finals


def summarize(finals: list[float]) -> dict[str, float]:
    return {
        "mean": statistics.fmean(finals),
        "sd": statistics.pstdev(finals),
        "share_above_half": sum(1 for p in finals if p > 0.5) / len(finals),
    }


def main() -> None:
    seeds = (1, 2, 3, 4)
    print("A. 盈亏平衡本圈层占比（由参数决定）:", round(break_even_in_share(), 3))
    for name, rates in (("neutral", NEUTRAL), ("hostile", HOSTILE)):
        prof = [reach_profile(s, rates) for s in seeds]
        pas = [pass_rates(s, rates) for s in seeds]
        for k in range(len(BATCHES)):
            vals = [p[k] for p in prof]
            pv = [p[k] for p in pas]
            print(f"  {name} 到达第{k + 1}批 {min(vals):.3f}–{max(vals):.3f}  单批通过 {min(pv):.3f}–{max(pv):.3f}")
    print("B. 四种估计（真实每次观看作用 BETA =", BETA, "）")
    ests = [estimates(s) for s in seeds]
    for key in ("naive", "topic", "per_view", "ab"):
        vals = [e[key] for e in ests]
        print(f"  {key}: {min(vals):.3f}–{max(vals):.3f}")
    print("C. 创作者追逐后台数字 vs 决策规则")
    for delta in (0.2, 0.0, -0.2):
        ch = [summarize(chase_noise(s, delta)) for s in seeds]
        dr = [summarize(decision_rule(s, delta)) for s in seeds]
        for label, rows in (("chase", ch), ("rule", dr)):
            m = [r["mean"] for r in rows]
            sd = [r["sd"] for r in rows]
            hi = [r["share_above_half"] for r in rows]
            print(f"  delta={delta:+.1f} {label}: 平均 p {min(m):.2f}–{max(m):.2f}  标准差 {min(sd):.2f}–{max(sd):.2f}  p>0.5 比例 {min(hi):.3f}–{max(hi):.3f}")


if __name__ == "__main__":
    main()
