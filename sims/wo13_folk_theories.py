"""WO-13 仿真：反向干预与"算法玄学"的证伪，只用标准库。

全部是机制推演。账号水平、单条噪声、限流幅度、检查口径都是示意值，
不是对 TikTok / Instagram 真实数值的估计。所有对数都是自然对数。

A. "扑街后补救"为什么看起来总有效（回归均值；对应 Eslami 等 2016 用户按自己的理论改做法、
   Kojah 等 2025 受访者"停更 2–4 天有助于缩短限流"的说法、Simmons 等 2011 假阳性）
   一个账号依次发布 N_VIDEOS_A 条视频。7 天对数观看 = 账号水平 + 单条噪声（标准差 SIGMA_A）；
   账号水平按 AR(1) 缓慢漂移（系数 RHO_A，稳态标准差 DRIFT_SD_A）。
   每条视频算它在"本条与之前 59 条"中的百分位，低于 FLOP_PCT（20）记为扑街。
   扑街之后，创作者对下一条做"补救"（改标题、删了重发、换标签、停更几天之类），补救的真实作用是
   true_effect（对数观看的加性提升，0 表示毫无作用）。比较两种看法：
     naive       每次扑街都补救，看"下一条是否比扑街那条好"、下一条百分位的平均；
     randomized  每次扑街抛硬币决定补救与否，比较两组下一条的百分位之差。
   只报告形状：即使补救毫无作用，"下一条比扑街那条好"的比例也很高，下一条百分位平均接近中间；
   随机对照下两组之差接近 0，补救有真实作用时差值为正。具体比例由 SIGMA_A 与漂移设定决定。

B. "我被限流了吗"：只看总观看的报警与按粉丝 / 非粉丝拆分的检查（对应 Instagram 官方：
   不符合推荐资格的内容仍正常分发给粉丝、只是尽量不推荐给非粉丝；CDT 2022 近一成美国用户认为
   自己被限流过；Le Merrer 等 2021 限流在 Twitter 上不是均匀分布）
   每条视频的粉丝观看与非粉丝观看分别取对数正态（标准差 SD_FOLLOWER、SD_NONFOLLOWER），
   另有两者共有的单条冲击（SD_SHARED）。三种情形：
     none         平台什么都没做；
     restriction  从第 RESTRICT_AT 条起 RESTRICT_LEN 条，非粉丝观看乘以 RESTRICT_FACTOR（推荐受限，示意）；
     decline      从同一位置起，粉丝与非粉丝观看都乘以 DECLINE_FACTOR（受众整体兴趣下降，不是限流）。
   三种报警规则：
     raw               最近 5 条总观看中位数 < 之前 30 条中位数的一半；
     split             最近 5 条非粉丝观看中位数 < 之前 30 条的一半，且最近 5 条粉丝观看中位数
                       >= 之前 30 条的 FOLLOWER_KEEP 倍（粉丝侧正常、只有推荐侧掉）；
     split_calibrated  同 split，但"一半"换成本账号前 RESTRICT_AT 条（假定无变化）上同一比值的
                       安慰剂分布 CALIB_Q 分位与 0.5 中的较小者。
   前 RESTRICT_AT 条只作历史与校准；之后的视频上报告：none 情形每 100 条视频的误报次数（报警后
   5 条内不重复计数）；restriction 情形变化开始后 10 条内报警的比例；decline 情形同一窗口内报警的比例
   （拆分规则不应把整体下降当作限流）。
   只报告形状：只看总观看的规则在什么都没发生时也会报警，并把受众整体下降大多误认作限流；
   只做拆分不减少误报（非粉丝侧本身噪声更大），但能区分两种情形；拆分加安慰剂校准后误报明显减少，
   代价是对真实限流的发现变慢。具体比率由各标准差、倍数与校准分位的设定决定。

C. 伪重复：把"视频 × 小时"快照当作独立样本（对应 Ibrahim 与 Girmay 2026 汇总小时快照时
   话题间覆盖差距 p < 10^-140，按账号分析后消失）
   两边各 K_ACCOUNTS 个账号，账号效应标准差 SD_ACCOUNT，每个账号 VIDEOS_PER_ACCOUNT 条视频，
   视频效应标准差 SD_VIDEO，每条视频 SNAPSHOTS 次小时快照（快照噪声标准差 SD_SNAPSHOT，很小，
   快照之间高度相关）。两边没有任何真实差别（零假设成立）。比较两种检验在 5% 水平的拒绝率：
     pooled   把全部快照当独立样本做两样本 z 检验；
     account  每个账号取平均，按账号做两样本 t 检验（自由度 2K − 2 的临界值）。
   只报告形状：零假设下汇总快照的检验大多数时候"发现差距"，按账号的检验拒绝率接近 5%。

D. 同时试很多"玄学"、边做边看：假阳性怎样累积（对应 Simmons 等 2011）
   创作者依次检验 N_TACTICS 条毫无作用的做法，每条按视频随机分组，每组 N_PER_GROUP 条，
   单条对数观看标准差 1，双侧 z 检验 5% 水平。三种做法：
     single   每条做法只在凑齐样本后检验一次；
     peeking  每组每多 PEEK_EVERY 条就看一次，一旦显著就宣布"有用"并停止；
     holm     只在凑齐样本后检验，并对 N_TACTICS 条做 Holm 校正。
   报告每条做法的假阳性率与"至少一条被宣布有用"的比例。这是多重比较的算术，不是发现。
"""
from __future__ import annotations

import math
import random
import statistics

# ---------------- 公共 ----------------

WINDOW = 60          # 百分位窗口："本条与之前 59 条"
SEEDS = (1, 2, 3, 4)


def percentile_in_window(values: list[float], i: int, window: int = WINDOW) -> float:
    """第 i 个值在 values[i-window+1 .. i] 中的百分位（0–100，严格小于它的比例 + 一半并列）。"""
    lo = max(0, i - window + 1)
    win = values[lo:i + 1]
    x = values[i]
    below = sum(1 for v in win if v < x)
    ties = sum(1 for v in win if v == x) - 1
    return 100.0 * (below + 0.5 * ties) / (len(win) - 1) if len(win) > 1 else 50.0


def _normal_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def two_sided_p(z: float) -> float:
    return 2.0 * (1.0 - _normal_cdf(abs(z)))


# ---------------- A. 扑街后补救与回归均值 ----------------

N_VIDEOS_A = 600
SIGMA_A = 1.0        # 单条对数观看噪声（示意值，与 WO-12 S-05 的假设标准差一致）
RHO_A = 0.98         # 账号水平的 AR(1) 系数（缓慢漂移）
DRIFT_SD_A = 0.4     # 账号水平的稳态标准差（示意值）
FLOP_PCT = 20.0


def _account_series(rng: random.Random, n: int, sigma: float, rho: float, drift_sd: float) -> list[float]:
    innov = drift_sd * math.sqrt(1.0 - rho * rho)
    level = rng.gauss(0.0, drift_sd)
    out = []
    for _ in range(n):
        level = rho * level + rng.gauss(0.0, innov)
        out.append(level + rng.gauss(0.0, sigma))
    return out


def flop_rescue(seed: int, true_effect: float = 0.0, n_accounts: int = 40,
                n_videos: int = N_VIDEOS_A, sigma: float = SIGMA_A,
                rho: float = RHO_A, drift_sd: float = DRIFT_SD_A) -> dict:
    """返回 naive 与 randomized 两种看法下的统计量（百分位口径）。"""
    rng = random.Random(seed)
    naive_better = naive_n = 0
    naive_next_pct: list[float] = []
    naive_flop_pct: list[float] = []
    treat_next: list[float] = []
    ctrl_next: list[float] = []
    for _ in range(n_accounts):
        base = _account_series(rng, n_videos, sigma, rho, drift_sd)
        # naive：每次扑街都补救
        vals = list(base)
        i = WINDOW - 1
        while i < n_videos - 1:
            p = percentile_in_window(vals, i)
            if p < FLOP_PCT:
                vals[i + 1] = base[i + 1] + true_effect
                p_next = percentile_in_window(vals, i + 1)
                naive_n += 1
                naive_better += int(vals[i + 1] > vals[i])
                naive_next_pct.append(p_next)
                naive_flop_pct.append(p)
                i += 2   # 补救的那条不再参与下一次判定的起点，避免连锁
            else:
                i += 1
        # randomized：每次扑街抛硬币
        vals = list(base)
        i = WINDOW - 1
        while i < n_videos - 1:
            p = percentile_in_window(vals, i)
            if p < FLOP_PCT:
                treated = rng.random() < 0.5
                if treated:
                    vals[i + 1] = base[i + 1] + true_effect
                p_next = percentile_in_window(vals, i + 1)
                (treat_next if treated else ctrl_next).append(p_next)
                i += 2
            else:
                i += 1
    return {
        "naive_n": naive_n,
        "naive_share_next_better": naive_better / naive_n,
        "naive_mean_flop_pct": statistics.fmean(naive_flop_pct),
        "naive_mean_next_pct": statistics.fmean(naive_next_pct),
        "rand_n_treat": len(treat_next),
        "rand_n_ctrl": len(ctrl_next),
        "rand_diff_pct": statistics.fmean(treat_next) - statistics.fmean(ctrl_next),
    }


# ---------------- B. 限流报警：总观看 vs 粉丝 / 非粉丝拆分 ----------------

N_VIDEOS_B = 400
MU_FOLLOWER = math.log(300.0)       # 粉丝观看对数均值（示意值）
MU_NONFOLLOWER = math.log(1500.0)   # 非粉丝观看对数均值（示意值）
SD_FOLLOWER = 0.4
SD_NONFOLLOWER = 1.1
SD_SHARED = 0.3
RESTRICT_AT = 200
RESTRICT_LEN = 20
RESTRICT_FACTOR = 0.2    # 推荐受限时非粉丝观看变为原来的 0.2 倍（示意值）
DECLINE_FACTOR = 0.45    # 受众整体兴趣下降时两侧都变为 0.45 倍（示意值）
FOLLOWER_KEEP = 0.8
RECENT = 5
BASELINE = 30


def _views_b(rng: random.Random, scenario: str, n: int = N_VIDEOS_B) -> tuple[list[float], list[float]]:
    fol, non = [], []
    for i in range(n):
        shared = rng.gauss(0.0, SD_SHARED)
        f = math.exp(MU_FOLLOWER + shared + rng.gauss(0.0, SD_FOLLOWER))
        g = math.exp(MU_NONFOLLOWER + shared + rng.gauss(0.0, SD_NONFOLLOWER))
        in_window = RESTRICT_AT <= i < RESTRICT_AT + RESTRICT_LEN
        if scenario == "restriction" and in_window:
            g *= RESTRICT_FACTOR
        elif scenario == "decline" and i >= RESTRICT_AT:
            f *= DECLINE_FACTOR
            g *= DECLINE_FACTOR
        fol.append(f)
        non.append(g)
    return fol, non


CALIB_Q = 0.02          # 安慰剂校准：本账号历史上无变化时期比值分布的 2% 分位


def _medians(xs: list[float], i: int) -> tuple[float, float]:
    recent = xs[i - RECENT + 1:i + 1]
    base = xs[i - RECENT - BASELINE + 1:i - RECENT + 1]
    return statistics.median(recent), statistics.median(base)


def _alarms(fol: list[float], non: list[float], i: int, calib: float) -> dict:
    """第 i 条发布后（含第 i 条）的三种报警。"""
    tot = [a + b for a, b in zip(fol, non)]
    t_r, t_b = _medians(tot, i)
    n_r, n_b = _medians(non, i)
    f_r, f_b = _medians(fol, i)
    follower_ok = f_r >= FOLLOWER_KEEP * f_b
    return {
        "raw": t_r < 0.5 * t_b,
        "split": n_r < 0.5 * n_b and follower_ok,
        "split_calibrated": n_r < calib * n_b and follower_ok,
    }


def _calibrate(non: list[float], end: int) -> float:
    """在第 end 条之前（假定没有平台变化）算安慰剂比值的 CALIB_Q 分位；不超过 0.5。"""
    ratios = []
    for i in range(RECENT + BASELINE - 1, end):
        r, b = _medians(non, i)
        ratios.append(r / b)
    ratios.sort()
    q = ratios[max(0, int(CALIB_Q * len(ratios)) - 1)]
    return min(0.5, q)


RULES = ("raw", "split", "split_calibrated")


def shadowban_alarms(seed: int, n_accounts: int = 60) -> dict:
    """前 RESTRICT_AT 条作历史（校准用），之后的视频上比较三种规则。

    none 情形：第 RESTRICT_AT 条之后每 100 条的误报次数（报警后 RECENT 条内不重复计数）；
    restriction / decline 情形：变化开始后 10 条内是否报警。
    """
    rng = random.Random(seed)
    fp = {k: 0 for k in RULES}
    checked = 0
    for _ in range(n_accounts):
        fol, non = _views_b(rng, "none")
        calib = _calibrate(non, RESTRICT_AT)
        cooldown = {k: -1 for k in RULES}
        for i in range(RESTRICT_AT, len(fol)):
            al = _alarms(fol, non, i, calib)
            for k in RULES:
                if al[k] and i > cooldown[k]:
                    fp[k] += 1
                    cooldown[k] = i + RECENT - 1
            checked += 1
    out = {f"false_alarms_per100_{k}": 100.0 * v / checked for k, v in fp.items()}
    for scen in ("restriction", "decline"):
        hit = {k: 0 for k in RULES}
        for _ in range(n_accounts):
            fol, non = _views_b(rng, scen)
            calib = _calibrate(non, RESTRICT_AT)
            got = {k: False for k in RULES}
            for i in range(RESTRICT_AT, RESTRICT_AT + 10):
                al = _alarms(fol, non, i, calib)
                for k in RULES:
                    got[k] |= al[k]
            for k in RULES:
                hit[k] += int(got[k])
        for k, v in hit.items():
            out[f"{scen}_detect10_{k}"] = v / n_accounts
    return out


# ---------------- C. 伪重复 ----------------

K_ACCOUNTS = 10
VIDEOS_PER_ACCOUNT = 40
SNAPSHOTS = 24
SD_ACCOUNT = 0.8
SD_VIDEO = 1.0
SD_SNAPSHOT = 0.05
T_CRIT_18 = 2.101   # t 分布自由度 18 的双侧 5% 临界值（2K − 2 = 18）


def _welch_z(a: list[float], b: list[float]) -> float:
    va, vb = statistics.variance(a), statistics.variance(b)
    return (statistics.fmean(a) - statistics.fmean(b)) / math.sqrt(va / len(a) + vb / len(b))


def pseudoreplication(seed: int, n_reps: int = 200, k: int = K_ACCOUNTS,
                      videos: int = VIDEOS_PER_ACCOUNT, snapshots: int = SNAPSHOTS,
                      side_effect: float = 0.0) -> dict:
    rng = random.Random(seed)
    rej_pooled = rej_account = 0
    for _ in range(n_reps):
        snaps = {0: [], 1: []}
        acc_means = {0: [], 1: []}
        for side in (0, 1):
            for _ in range(k):
                a = rng.gauss(0.0, SD_ACCOUNT) + (side_effect if side == 1 else 0.0)
                vid_vals = []
                for _ in range(videos):
                    v = a + rng.gauss(0.0, SD_VIDEO)
                    vid_vals.append(v)
                    snaps[side].extend(v + rng.gauss(0.0, SD_SNAPSHOT) for _ in range(snapshots))
                acc_means[side].append(statistics.fmean(vid_vals))
        if abs(_welch_z(snaps[0], snaps[1])) > 1.96:
            rej_pooled += 1
        # 按账号：等方差两样本 t
        a0, a1 = acc_means[0], acc_means[1]
        sp = math.sqrt((statistics.variance(a0) + statistics.variance(a1)) / 2.0)
        t = (statistics.fmean(a1) - statistics.fmean(a0)) / (sp * math.sqrt(2.0 / k))
        if abs(t) > T_CRIT_18:
            rej_account += 1
    return {"reject_pooled": rej_pooled / n_reps, "reject_account": rej_account / n_reps}


# ---------------- D. 多重检验与边做边看 ----------------

N_TACTICS = 5
N_PER_GROUP = 30
PEEK_EVERY = 5


def _z_at(x: list[float], y: list[float]) -> float:
    n = len(x)
    return (statistics.fmean(x) - statistics.fmean(y)) / math.sqrt(2.0 / n)   # 已知标准差 1


def multiple_testing(seed: int, n_reps: int = 2000, n_tactics: int = N_TACTICS,
                     n_per_group: int = N_PER_GROUP, peek_every: int = PEEK_EVERY) -> dict:
    rng = random.Random(seed)
    fp_single = fp_peek = 0
    any_single = any_peek = any_holm = 0
    for _ in range(n_reps):
        ps = []
        a_single = a_peek = False
        for _ in range(n_tactics):
            x = [rng.gauss(0.0, 1.0) for _ in range(n_per_group)]
            y = [rng.gauss(0.0, 1.0) for _ in range(n_per_group)]
            p = two_sided_p(_z_at(x, y))
            ps.append(p)
            if p < 0.05:
                fp_single += 1
                a_single = True
            stopped = False
            for m in range(peek_every, n_per_group + 1, peek_every):
                if two_sided_p(_z_at(x[:m], y[:m])) < 0.05:
                    stopped = True
                    break
            if stopped:
                fp_peek += 1
                a_peek = True
        any_single += int(a_single)
        any_peek += int(a_peek)
        # Holm
        order = sorted(ps)
        holm_reject = False
        for j, p in enumerate(order):
            if p < 0.05 / (n_tactics - j):
                holm_reject = True
            else:
                break
        any_holm += int(holm_reject)
    total = n_reps * n_tactics
    return {
        "fpr_single": fp_single / total,
        "fpr_peeking": fp_peek / total,
        "any_single": any_single / n_reps,
        "any_peeking": any_peek / n_reps,
        "any_holm": any_holm / n_reps,
    }


def _rng(vals: list[float]) -> str:
    return f"{min(vals):.2f}–{max(vals):.2f}"


def main() -> None:
    print("A. 扑街后补救（4 个种子）")
    for eff in (0.0, 0.3):
        rs = [flop_rescue(s, true_effect=eff) for s in SEEDS]
        print(f"  补救真实作用 {eff}: 下一条比扑街那条好的比例 "
              f"{_rng([r['naive_share_next_better'] for r in rs])}，扑街平均百分位 "
              f"{_rng([r['naive_mean_flop_pct'] for r in rs])}，下一条平均百分位 "
              f"{_rng([r['naive_mean_next_pct'] for r in rs])}；随机对照两组差（百分位点）"
              f"{_rng([r['rand_diff_pct'] for r in rs])}，每组约 "
              f"{min(r['rand_n_ctrl'] for r in rs)}–{max(r['rand_n_treat'] for r in rs)} 次")
    rs = [flop_rescue(s, true_effect=0.0, drift_sd=0.0) for s in SEEDS[:2]]
    print(f"  无账号漂移对照（2 个种子）: 下一条更好比例 {_rng([r['naive_share_next_better'] for r in rs])}")
    print("B. 限流报警（4 个种子，每个 60 个账号）")
    rb = [shadowban_alarms(s) for s in SEEDS]
    for pre in ("false_alarms_per100", "restriction_detect10", "decline_detect10"):
        for k in RULES:
            key = f"{pre}_{k}"
            print(f"  {key}: {_rng([r[key] for r in rb])}")
    print("C. 伪重复（4 个种子，每个 200 次重复）")
    rc = [pseudoreplication(s) for s in SEEDS]
    print(f"  零假设下拒绝率：汇总快照 {_rng([r['reject_pooled'] for r in rc])}，"
          f"按账号 {_rng([r['reject_account'] for r in rc])}")
    rc2 = [pseudoreplication(s, side_effect=1.0) for s in SEEDS[:2]]
    print(f"  两边真实差 1.0 时按账号拒绝率（2 个种子）：{_rng([r['reject_account'] for r in rc2])}")
    print("D. 多重检验（4 个种子，每个 2000 次重复）")
    rd = [multiple_testing(s) for s in SEEDS]
    for key in ("fpr_single", "fpr_peeking", "any_single", "any_peeking", "any_holm"):
        print(f"  {key}: {_rng([r[key] for r in rd])}")


if __name__ == "__main__":
    main()
