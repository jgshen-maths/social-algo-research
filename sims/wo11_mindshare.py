"""WO-11 仿真：公域爆款到长期心智转化，只用标准库。

全部是机制推演，观看量、关注转化率、记忆参数、曝光与回忆概率都是示意值，
不是对 TikTok / Instagram 真实数值的估计。

A. 爆款之后的"基线抬升"怎么测（假设 H1；对应 Sangiorgio 等 2024"多数爆发不带来持续增长、效果依赖爆发前的走势"）
   账号每条视频的对数观看 = 账号潜在状态 L_t + 单条噪声。L_t 是 AR(1)：L_t = RHO × L_{t-1} + 噪声，
   表示题材热度、发布节奏等会延续几条视频的因素（示意）。"爆款"定义为对数观看超过全部视频 99 分位的视频。
   爆款带来的真实因果作用只走一条路：新增粉丝 = 爆款观看 × FOLLOW_RATE，之后每条视频多出
   新增粉丝 × FOLLOWER_DELIVERY × NEW_FOLLOWER_AFFINITY 次观看（新粉丝来自推荐流，兴趣匹配度低于老粉丝，示意）。
   比较两种估计"爆款抬升了之后的基线"的做法：
     long_baseline  爆款后 10 条的平均对数观看 − 爆款前第 11 至 40 条的平均（与远期基线比）；
     symmetric      爆款后 10 条 − 爆款前紧邻 10 条（两侧都不含爆款本身）。
   只报告形状：RHO > 0 时，爆款出现在潜在状态偏高的时段，爆款前后紧邻的视频都偏高，
   与远期基线比会把"本来就在高位"误当作"爆款抬升了基线"；对称窗口在平稳 AR(1) 下两侧偏高的部分相互抵消，
   接近真实的粉丝通道作用。粉丝通道作用的大小 ≈ 新增粉丝 × 送达率 × 匹配度 / 原有每条观看，
   是设定的算术结果，不是发现；它与"推荐流中来自关注的观看占比"同向（C-WO02-11 约一成）。

B. 集中发布与间隔发布对长期记忆的作用（假设 H3；对应 Sahni 2015 间隔效应、Murre 与 Dros 2015 遗忘曲线）
   记忆可提取度 R(t) = exp(−距上次接触的天数 / S)，S 是记忆稳定度（示意的指数遗忘，Murre 与 Dros 的曲线前快后慢，
   这里只取单调衰减的形状）。每次接触时 S ← S × (1 + GAIN × (1 − R_接触时))：接触时忘得越多，巩固越多。
   GAIN 是"间隔收益"参数：GAIN = 0 表示稳定度增长与间隔无关。
   比较同样 3 次接触的两种排法：massed（第 0、0.1、0.2 天）与 spaced（第 0、7、14 天），
   在"距最后一次接触同样天数"时测回忆，排除"最后一次接触更近"的差别。
   只报告形状：GAIN > 0 时 spaced 在同样间隔后的回忆高于 massed，且间隔越长差别越大；GAIN = 0 时差别消失。
   间隔是否有收益由 GAIN 的设定决定，仿真只说明"想看到间隔收益，要在相同距末次接触天数时比较"。

C. 心智指标的测量：看过与没看过的人比较，还是随机留出（假设 H4；对应 Gordon 等 2019 观察性方法多高估广告作用）
   每位用户有原有亲近度 a ~ N(0, 1)。推荐与投放更常把内容送给亲近度高的人：
   曝光概率 = logistic(ALPHA + BETA × a)。品牌或系列回忆概率 = logistic(R0 + GAMMA × a + TAU × 曝光)。
   比较三种估计（都换算成回忆率的差，单位为百分点）：
     naive      曝光者回忆率 − 未曝光者回忆率（问卷只问"看没看过"）；
     holdout    在符合曝光条件的人中随机留出 HOLDOUT 比例不投放：投放组回忆率 − 留出组回忆率
                （意向处理，投放组里没被送达的人也算在内，与平台 lift 的随机分组思路一致）；
     truth      同一批人全部曝光与全部不曝光时回忆率之差的期望（用同一亲近度抽样直接算）；
     truth_delivered  只对"会被送达的人"（按曝光概率加权）算的同一差值，holdout 除以送达率估计的是它。
   只报告形状：BETA > 0 时 naive 远高于真实作用；holdout 按送达率稀释但不含选择偏差，
   除以送达率后接近 truth_delivered；BETA = 0 时 naive 与 truth 一致。
"""
from __future__ import annotations

import math
import random
import statistics

# ---------------- A. 爆款前后的基线 ----------------

N_VIDEOS = 4000            # 一个账号的视频条数（示意值，取大是为了让 99 分位以上有足够多爆款）
RHO = 0.7                  # 潜在状态的延续性（示意值）
STATE_SD = 0.5             # 潜在状态每步噪声标准差（对数尺度，示意值）
VIDEO_SD = 0.8             # 单条视频噪声标准差（对数尺度，示意值）
BASE_LOG_VIEWS = math.log(1000.0)   # 账号典型每条观看约 1000（示意值）
HIT_QUANTILE = 0.99        # 爆款门槛：全部视频对数观看的 99 分位
FOLLOWERS0 = 2000.0        # 初始粉丝数（示意值）
FOLLOW_RATE = 0.003        # 爆款每次观看带来的新增关注（示意值）
FOLLOWER_DELIVERY = 0.10   # 每条新视频送达的粉丝比例（示意值，与 C-WO02-11 约一成来自关注同量级）
NEW_FOLLOWER_AFFINITY = 0.5   # 推荐流带来的新粉丝相对老粉丝的观看意愿（示意值）
WINDOW = 10                # 对称窗口的条数
FAR_START, FAR_END = 11, 40   # 远期基线：爆款前第 11 至 40 条


def _quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    idx = min(len(s) - 1, max(0, int(q * len(s))))
    return s[idx]


def simulate_account(rng: random.Random, rho: float = RHO, n: int = N_VIDEOS,
                     follow_effect: bool = True) -> list[float]:
    """返回每条视频的对数观看。follow_effect=False 时爆款不带来任何因果作用。"""
    state = 0.0
    latent: list[float] = []
    noise: list[float] = []
    for _ in range(n):
        state = rho * state + rng.gauss(0.0, STATE_SD)
        latent.append(state)
        noise.append(rng.gauss(0.0, VIDEO_SD))
    raw = [BASE_LOG_VIEWS + latent[i] + noise[i] for i in range(n)]
    if not follow_effect:
        return raw
    thr = _quantile(raw, HIT_QUANTILE)
    extra_views = 0.0   # 新增粉丝带来的每条额外观看（累积）
    out: list[float] = []
    for v in raw:
        views = math.exp(v) + extra_views
        out.append(math.log(views))
        if v >= thr:
            gained = math.exp(v) * FOLLOW_RATE
            extra_views += gained * FOLLOWER_DELIVERY * NEW_FOLLOWER_AFFINITY
    return out


def hit_estimates(seed: int, rho: float = RHO, follow_effect: bool = True,
                  n_accounts: int = 30) -> dict[str, float]:
    """返回两种估计的平均值（对数尺度），以及粉丝通道的算术作用（对数尺度）。"""
    rng = random.Random(seed)
    longb: list[float] = []
    sym: list[float] = []
    chan: list[float] = []
    for _ in range(n_accounts):
        lv = simulate_account(rng, rho=rho, follow_effect=follow_effect)
        thr = _quantile(lv, HIT_QUANTILE)
        hits = [i for i, v in enumerate(lv) if v >= thr]
        for i in hits:
            if i - FAR_END < 0 or i + WINDOW >= len(lv):
                continue
            # 窗口里如果还有别的爆款，跳过，避免把两次爆款混在一起
            if any(j in hits for j in range(i - FAR_END, i + WINDOW + 1) if j != i):
                continue
            after = statistics.fmean(lv[i + 1:i + 1 + WINDOW])
            before = statistics.fmean(lv[i - WINDOW:i])
            far = statistics.fmean(lv[i - FAR_END:i - FAR_START + 1])
            longb.append(after - far)
            sym.append(after - before)
            gained = math.exp(lv[i]) * FOLLOW_RATE
            chan.append(math.log1p(gained * FOLLOWER_DELIVERY * NEW_FOLLOWER_AFFINITY / math.exp(BASE_LOG_VIEWS)))
    channel = (statistics.fmean(chan) if chan else 0.0) if follow_effect else 0.0
    return {
        "long_baseline": statistics.fmean(longb) if longb else float("nan"),
        "symmetric": statistics.fmean(sym) if sym else float("nan"),
        "channel": channel,
        "n_hits": float(len(sym)),
    }


# ---------------- B. 集中与间隔 ----------------

S0 = 4.0          # 第一次接触后的记忆稳定度（天，示意值）
GAIN = 1.0        # 间隔收益参数（示意值）
MASSED = (0.0, 0.1, 0.2)
SPACED = (0.0, 7.0, 14.0)


def recall_after(schedule: tuple[float, ...], lag_days: float, gain: float = GAIN,
                 s0: float = S0) -> float:
    """按给定接触时间表，返回最后一次接触后 lag_days 天的可提取度。"""
    s = s0
    last = schedule[0]
    for t in schedule[1:]:
        r = math.exp(-(t - last) / s)
        s = s * (1.0 + gain * (1.0 - r))
        last = t
    return math.exp(-lag_days / s)


def spacing_table(gain: float = GAIN, lags: tuple[float, ...] = (1.0, 7.0, 28.0)) -> dict[float, tuple[float, float]]:
    return {lag: (recall_after(MASSED, lag, gain), recall_after(SPACED, lag, gain)) for lag in lags}


# ---------------- C. 心智指标的测量 ----------------

ALPHA = -1.0      # 曝光概率截距（示意值）
BETA = 1.5        # 亲近度对曝光的作用（示意值；推荐与定向越按兴趣送，BETA 越大）
R0 = -1.5         # 回忆概率截距（示意值）
GAMMA_A = 1.2     # 原有亲近度对回忆的作用（示意值）
TAU = 0.3         # 曝光对回忆的真实作用（对数几率，示意值）
HOLDOUT = 0.3     # 随机留出比例（示意值）
N_USERS = 100000


def _logistic(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def measurement_estimates(seed: int, beta: float = BETA, n: int = N_USERS) -> dict[str, float]:
    """返回三种估计（百分点）与送达率。"""
    rng = random.Random(seed)
    exp_rec: list[int] = []
    unexp_rec: list[int] = []
    treat_rec: list[int] = []
    hold_rec: list[int] = []
    truth_terms: list[float] = []
    att_num = 0.0
    att_den = 0.0
    delivered = 0
    treat_n = 0
    for _ in range(n):
        a = rng.gauss(0.0, 1.0)
        p_exp = _logistic(ALPHA + beta * a)
        held = rng.random() < HOLDOUT
        exposed = (not held) and (rng.random() < p_exp)
        p_rec = _logistic(R0 + GAMMA_A * a + (TAU if exposed else 0.0))
        rec = 1 if rng.random() < p_rec else 0
        eff = _logistic(R0 + GAMMA_A * a + TAU) - _logistic(R0 + GAMMA_A * a)
        truth_terms.append(eff)
        att_num += p_exp * eff
        att_den += p_exp
        if held:
            hold_rec.append(rec)
        else:
            treat_n += 1
            treat_rec.append(rec)
            delivered += 1 if exposed else 0
            (exp_rec if exposed else unexp_rec).append(rec)
    delivery = delivered / treat_n
    naive = statistics.fmean(exp_rec) - statistics.fmean(unexp_rec)
    holdout = statistics.fmean(treat_rec) - statistics.fmean(hold_rec)
    return {
        "naive": 100 * naive,
        "holdout": 100 * holdout,
        "holdout_per_delivered": 100 * holdout / delivery,
        "truth": 100 * statistics.fmean(truth_terms),
        "truth_delivered": 100 * att_num / att_den,
        "delivery": delivery,
    }


def main() -> None:
    print("A. 爆款前后的基线（对数观看差，均值；4 个随机种子）")
    for rho in (RHO, 0.0):
        for fe in (True, False):
            rows = [hit_estimates(s, rho=rho, follow_effect=fe) for s in (1, 2, 3, 4)]
            lb = [r["long_baseline"] for r in rows]
            sy = [r["symmetric"] for r in rows]
            ch = [r["channel"] for r in rows]
            print(f"  RHO={rho} 粉丝通道={'有' if fe else '无'}  远期基线差 {min(lb):.3f}–{max(lb):.3f}  "
                  f"对称窗口差 {min(sy):.3f}–{max(sy):.3f}  算术粉丝通道 {min(ch):.4f}–{max(ch):.4f}  "
                  f"爆款数 {int(min(r['n_hits'] for r in rows))}–{int(max(r['n_hits'] for r in rows))}")
    print("B. 同样 3 次接触，距最后一次接触 lag 天的可提取度（massed, spaced）")
    for g in (GAIN, 0.0):
        tab = spacing_table(g)
        print(f"  GAIN={g}: " + "；".join(f"{int(k)} 天 {m:.3f} / {s:.3f}" for k, (m, s) in tab.items()))
    print("C. 心智指标的测量（百分点；4 个随机种子）")
    for b in (BETA, 0.0):
        rows = [measurement_estimates(s, beta=b) for s in (1, 2, 3, 4)]
        for key in ("naive", "holdout", "holdout_per_delivered", "truth", "truth_delivered"):
            xs = [r[key] for r in rows]
            print(f"  BETA={b} {key}: {min(xs):.2f}–{max(xs):.2f}")
        print(f"  BETA={b} 送达率: {min(r['delivery'] for r in rows):.3f}–{max(r['delivery'] for r in rows):.3f}")


if __name__ == "__main__":
    main()
