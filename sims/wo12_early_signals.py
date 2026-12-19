"""WO-12 仿真：算法预判与早期信号捕捉，只用标准库。

全部是机制推演，级联参数、趋势寿命、探测器准确率、平台改版幅度都是示意值，
不是对 TikTok / Instagram 真实数值的估计。

A. 早期计数能预测多少，事前知识的上限在哪里（对应 Szabo 与 Huberman 2010 早期与后期对数流行度强相关、
   Martin 等 2016 级联规模可解释方差低于一半、Salganik 等 2006 社会影响增加不可预测性）
   每条内容 i 有固有的扩散系数 n_i（每次观看平均再带来的观看数，示意的"内容质量"），
   n_i ~ 均匀分布 [N_LOW, N_HIGH]。发布时得到 Poisson(M0) 次初始曝光；之后每次观看按 Poisson(n_i)
   产生下一代观看，代际延迟服从均值 TAU 小时的指数分布（分支过程版的自激点过程）。观察到 T_END 小时。
   比较三种预测"最终规模"的办法，都在对数尺度上算解释方差 R²：
     early_t     用 t 小时内的计数（log(1+N_t)）做线性预测；
     ex_ante     完全知道 n_i 与 M0（事前知识的上限），用同参数重复运行的平均对数规模做预测；
     ex_ante_noisy  对 n_i 的估计带噪声（标准差 QUALITY_NOISE）时的同一预测。
   另报告"按 24 小时计数选前 20%"在最终规模前 20% 中的命中比例（精确率）。
   早期计数的 R² 取决于观察时间占内容寿命的比例：TAU 改为 24 小时时，同样 24 小时的 R² 明显更低。
   只报告形状：早期计数的 R² 随观察时间上升；即使完全知道参数，事前预测的 R² 也明显低于 1
   （最终规模的一部分方差来自级联本身的随机性），参数估计稍有噪声上限就更低。
   R² 的具体数值由 n_i 的分布、M0 与 TAU 决定，不是对平台的估计。

B. 趋势探测：提前量、制作延迟与精确率（对应 Chen、Nikolov 与 Shah 2013 平衡样本上真阳性 95%、
   假阳性 4%，以及 Publicis 2026 澳大利亚趋势寿命中位数 3 天）
   B1 时间：一个趋势的关注度随时间是 gamma 形状（形状参数 SHAPE），寿命（累计关注达到 95% 的时间）
       服从中位数 LIFE_MEDIAN 天的对数正态分布。创作者在累计关注达到 DETECT_SHARE 时发现趋势，
       再用 lag 天做出视频；报告发布时剩下的关注比例（各趋势平均）。
   B2 精确率：探测器在平衡样本上真阳性率 TPR、假阳性率 FPR；在真实候选流里只有 base_rate 的候选会成为趋势。
       精确率 = TPR × p /（TPR × p + FPR × (1 − p)），蒙特卡洛核对。这是贝叶斯算术，不是发现：
       平衡样本上的准确率不能直接搬到趋势稀少的候选流。
   只报告形状：寿命短的趋势，同样的制作延迟吃掉的关注比例更大；趋势越稀少，同一探测器的精确率越低。

C. 平台改版后的漂移：绝对门槛与账号内相对门槛（对应 Lee 等 2025 用历史数据训练的流行度模型很快退化）
   一个账号依次发布 N_VIDEOS_C 条视频。7 天对数观看 = 账号水平 + 单条噪声；24 小时对数观看 =
   7 天对数观看 + log(early_share) + 测量噪声，early_share 是 24 小时观看占 7 天的比例。
   第 SHIFT_AT 条起平台改版：early_share 从 SHARE_BEFORE 变为 SHARE_AFTER（分发变慢，示意）。
   目标：这条视频 7 天观看进入"本条与之前 59 条"共 60 条的前 20%（与 WO-08 S-01 同口径）。
   两种预判规则：
     absolute  24 小时观看 >= 校准期（改版前前 60 条）24 小时观看的 80 分位（固定数值）；
     relative  24 小时观看在"本条与之前 59 条"的 24 小时观看中处于前 20%（滚动百分位）。
   分改版前、改版后过渡期（改版后前 WINDOW_C 条）、改版后稳定期报告召回率与精确率。
   只报告形状：分发变慢时绝对门槛的召回率在改版后显著下降，相对门槛在滚动窗口换完之后恢复；
   过渡期两者都受影响。下降幅度由 SHARE_AFTER / SHARE_BEFORE 的设定决定，不是发现。
"""
from __future__ import annotations

import math
import random
import statistics

# ---------------- A. 早期计数与事前上限 ----------------

N_LOW, N_HIGH = 0.30, 0.90   # 扩散系数范围（示意值，均小于 1，级联有限）
M0 = 20.0                    # 初始曝光次数的均值（示意值）
TAU = 8.0                    # 代际延迟均值（小时，示意值）
T_END = 168.0                # 观察 7 天
OBS_HOURS = (1.0, 2.0, 6.0, 24.0, 48.0)
N_ITEMS = 500                # 每个种子的内容条数
N_REPLICATES = 10            # 估计事前上限时同参数重复运行次数
QUALITY_NOISE = 0.05         # 对扩散系数估计的噪声标准差（示意值）
TOP_SHARE = 0.20             # "前 20%"


def _poisson(rng: random.Random, lam: float) -> int:
    """Knuth 算法；lam 较大时用正态近似。"""
    if lam <= 0:
        return 0
    if lam > 50:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    limit = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def cascade_times(rng: random.Random, n: float, m0: float = M0, tau: float = TAU,
                  t_end: float = T_END) -> list[float]:
    """返回观察期内全部观看的时间点（小时）。"""
    times: list[float] = []
    frontier = [0.0 for _ in range(_poisson(rng, m0))]
    while frontier:
        nxt: list[float] = []
        for t in frontier:
            if t > t_end:
                continue
            times.append(t)
            for _ in range(_poisson(rng, n)):
                nxt.append(t + rng.expovariate(1.0 / tau))
        frontier = nxt
    return times


def _r2(pred: list[float], obs: list[float]) -> float:
    """线性回归 obs ~ pred 的 R²（即相关系数平方）。"""
    if len(set(pred)) < 2:
        return 0.0
    r = statistics.correlation(pred, obs)
    return r * r


def predictability(seed: int, n_items: int = N_ITEMS, n_rep: int = N_REPLICATES,
                   quality_noise: float = QUALITY_NOISE, tau: float = TAU) -> dict:
    rng = random.Random(seed)
    finals, early = [], {h: [] for h in OBS_HOURS}
    ex_ante, ex_noisy = [], []
    for _ in range(n_items):
        n = rng.uniform(N_LOW, N_HIGH)
        times = cascade_times(rng, n, tau=tau)
        finals.append(math.log1p(len(times)))
        for h in OBS_HOURS:
            early[h].append(math.log1p(sum(1 for t in times if t <= h)))
        # 事前上限：同参数独立重复运行的平均对数规模
        reps = [math.log1p(len(cascade_times(rng, n, tau=tau))) for _ in range(n_rep)]
        ex_ante.append(statistics.fmean(reps))
        n_hat = min(N_HIGH, max(N_LOW, n + rng.gauss(0.0, quality_noise)))
        reps_n = [math.log1p(len(cascade_times(rng, n_hat, tau=tau))) for _ in range(n_rep)]
        ex_noisy.append(statistics.fmean(reps_n))
    out = {f"early_{int(h)}h": _r2(early[h], finals) for h in OBS_HOURS}
    out["ex_ante"] = _r2(ex_ante, finals)
    out["ex_ante_noisy"] = _r2(ex_noisy, finals)
    # 按 24 小时计数选前 20% 的精确率
    k = max(1, int(round(TOP_SHARE * n_items)))
    order_final = sorted(range(n_items), key=lambda i: finals[i], reverse=True)
    top_final = set(order_final[:k])
    jitter = random.Random(seed + 999)
    order_24 = sorted(range(n_items), key=lambda i: (early[24.0][i], jitter.random()), reverse=True)
    out["precision_top20_by_24h"] = len(top_final & set(order_24[:k])) / k
    order_1 = sorted(range(n_items), key=lambda i: (early[1.0][i], jitter.random()), reverse=True)
    out["precision_top20_by_1h"] = len(top_final & set(order_1[:k])) / k
    return out


# ---------------- B. 趋势探测 ----------------

SHAPE = 2.0              # 关注度曲线的 gamma 形状参数（示意值）
LIFE_MEDIAN = 3.0        # 寿命中位数（天），取 Publicis 2026 澳大利亚中位数作示意
LIFE_SIGMA = 0.8         # 寿命对数标准差（示意值）
DETECT_SHARE = 0.10      # 累计关注达到 10% 时被创作者发现（示意值）
LIFE_QUANTILE = 0.95     # 寿命定义：累计关注达到 95% 的时间
TPR, FPR = 0.95, 0.04    # Chen 等 2013 平衡样本上的真阳性与假阳性率


def _gamma2_cdf(x: float) -> float:
    """形状参数 2、尺度 1 的 gamma 分布函数。"""
    if x <= 0:
        return 0.0
    return 1.0 - math.exp(-x) * (1.0 + x)


def _gamma2_quantile(q: float) -> float:
    lo, hi = 0.0, 50.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if _gamma2_cdf(mid) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def remaining_share(life_days: float, lag_days: float, detect_share: float = DETECT_SHARE) -> float:
    """寿命为 life_days 的趋势，在累计关注达到 detect_share 时发现、lag_days 后发布，剩余关注比例。"""
    assert SHAPE == 2.0, "只实现了形状参数 2"
    scale = life_days / _gamma2_quantile(LIFE_QUANTILE)
    t_detect = _gamma2_quantile(detect_share) * scale
    return 1.0 - _gamma2_cdf((t_detect + lag_days) / scale)


def trend_timing(seed: int, lags=(0.5, 1.0, 2.0, 3.0), n_trends: int = 4000,
                 life_median: float = LIFE_MEDIAN) -> dict:
    rng = random.Random(seed)
    lives = [math.exp(math.log(life_median) + rng.gauss(0.0, LIFE_SIGMA)) for _ in range(n_trends)]
    return {lag: statistics.fmean(remaining_share(L, lag) for L in lives) for lag in lags}


def alert_precision(seed: int, base_rate: float, n_candidates: int = 200_000,
                    tpr: float = TPR, fpr: float = FPR) -> dict:
    rng = random.Random(seed)
    tp = fp = 0
    for _ in range(n_candidates):
        is_trend = rng.random() < base_rate
        alarm = rng.random() < (tpr if is_trend else fpr)
        if alarm and is_trend:
            tp += 1
        elif alarm:
            fp += 1
    analytic = tpr * base_rate / (tpr * base_rate + fpr * (1 - base_rate))
    return {"mc": tp / (tp + fp) if tp + fp else 0.0, "analytic": analytic}


# ---------------- C. 改版漂移 ----------------

N_VIDEOS_C = 360
SHIFT_AT = 180
WINDOW_C = 60            # 滚动窗口：本条与之前 59 条
LEVEL_SD = 0.0           # 账号水平固定（示意，单独看分发时间形状的变化）
VIDEO_SD_C = 1.0         # 单条 7 天对数观看噪声（示意值）
MEASURE_SD = 0.35        # 24 小时相对 7 天的单条噪声（示意值）
SHARE_BEFORE = 0.50      # 改版前 24 小时观看占 7 天的比例（示意值）
SHARE_AFTER = 0.25       # 改版后（分发变慢，示意值）
BASE_LOG = math.log(2000.0)


def _top_share_flag(values: list[float], i: int, window: int, share: float) -> bool:
    """values[i] 是否在 values[i-window+1 .. i] 中处于前 share（含并列按严格大于计数）。"""
    win = values[i - window + 1: i + 1]
    k = max(1, int(round(share * window)))
    higher = sum(1 for v in win if v > values[i])
    return higher < k


def drift(seed: int, share_after: float = SHARE_AFTER, n_accounts: int = 40) -> dict:
    stats = {ph: {"abs": [0, 0, 0], "rel": [0, 0, 0]} for ph in ("before", "transition", "after")}
    # 每个列表：[命中数（预测为真且目标为真）, 预测为真数, 目标为真数]
    for a in range(n_accounts):
        rng = random.Random(seed * 1000 + a)
        log7, log24 = [], []
        for i in range(N_VIDEOS_C):
            v7 = BASE_LOG + rng.gauss(0.0, VIDEO_SD_C)
            share = SHARE_BEFORE if i < SHIFT_AT else share_after
            log7.append(v7)
            log24.append(v7 + math.log(share) + rng.gauss(0.0, MEASURE_SD))
        calib = sorted(log24[:WINDOW_C])
        abs_thr = calib[int(0.8 * (WINDOW_C - 1))]
        for i in range(WINDOW_C, N_VIDEOS_C):
            target = _top_share_flag(log7, i, WINDOW_C, TOP_SHARE)
            pred_abs = log24[i] >= abs_thr
            pred_rel = _top_share_flag(log24, i, WINDOW_C, TOP_SHARE)
            if i < SHIFT_AT:
                ph = "before"
            elif i < SHIFT_AT + WINDOW_C:
                ph = "transition"
            else:
                ph = "after"
            for name, pred in (("abs", pred_abs), ("rel", pred_rel)):
                s = stats[ph][name]
                s[0] += int(pred and target)
                s[1] += int(pred)
                s[2] += int(target)
    out = {}
    for ph, d in stats.items():
        for name, (hit, npred, ntrue) in d.items():
            out[f"{name}_{ph}_recall"] = hit / ntrue if ntrue else 0.0
            out[f"{name}_{ph}_precision"] = hit / npred if npred else float("nan")
    return out


def main() -> None:
    print("A. 早期计数与事前上限（4 个种子）")
    for seed in (1, 2, 3, 4):
        res = predictability(seed)
        print(seed, {k: round(v, 3) for k, v in res.items()})
    print("A''. 代际延迟 TAU = 24 小时（24 小时只覆盖更小一部分寿命）")
    for seed in (1, 2):
        res = predictability(seed, tau=24.0, n_rep=4)
        print(seed, {k: round(res[k], 3) for k in ("early_6h", "early_24h", "early_48h", "precision_top20_by_24h")})
    print("A'. 扩散系数估计噪声 0.15")
    for seed in (1, 2):
        res = predictability(seed, quality_noise=0.15)
        print(seed, {k: round(res[k], 3) for k in ("ex_ante", "ex_ante_noisy")})
    print("B1. 趋势剩余关注比例（寿命中位数 3 天 / 7 天）")
    for seed in (1, 2, 3, 4):
        print(seed, {k: round(v, 3) for k, v in trend_timing(seed).items()},
              {k: round(v, 3) for k, v in trend_timing(seed, life_median=7.0).items()})
    print("B2. 探测精确率")
    for p in (0.5, 0.05, 0.01, 0.001):
        print(p, [round(alert_precision(s, p)["mc"], 3) for s in (1, 2, 3, 4)],
              round(alert_precision(1, p)["analytic"], 3))
    print("C. 改版漂移（4 个种子）")
    for seed in (1, 2, 3, 4):
        res = drift(seed)
        print(seed, {k: round(v, 3) for k, v in res.items()})
    print("C'. 不改版（share_after = share_before）")
    for seed in (1, 2):
        res = drift(seed, share_after=SHARE_BEFORE)
        print(seed, {k: round(v, 3) for k, v in res.items() if "recall" in k})


if __name__ == "__main__":
    main()
