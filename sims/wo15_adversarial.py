"""WO-15 仿真：对抗失效与外部虚假互动对自有实验的污染，只用标准库。

全部是机制推演。作用大小、噪声、改版时间、污染概率都是示意值，
不是对 TikTok / Instagram 真实数值的估计。作用大小以"单条视频结果的标准差"为单位。

A. 已验证策略的对抗失效与到期复验（对应 Manheim 2018 古德哈特定律、Hardt 等 2015 策略性分类、
   Perdomo 等 2020 表演性预测、Hron 等 2022 曝光博弈；Facebook 2017 对互动诱饵的定向降权是平台反制的实例）
   一个账号有 N_POSTS 条发布。某条做法开始时已"验证有效"并常规采用，作用为 EFFECT_BEFORE。
   在第 T 条（T 在 [PATCH_LO, PATCH_HI] 均匀抽取）之后，平台改版或同行拥挤使作用变为 effect_after。
   复验方案：每隔 retest_every 条发布开启一个复验期，期内逐条抛硬币，直到两组各满 N_PER_GROUP 条，
   然后按正态近似算两组差的 95% 区间。两种判定规则：
     refute   只有区间上限 < 0（被推翻）才停用；
     support  区间下限 > 0（仍被支持）才继续常规采用，否则停用、回到不默认采用。
   停用后不再复验。报告：
     harmful_uses   改版之后仍采用该做法的条数（作用已为负时的"误用"）；
     false_stop     从未改版（作用一直为 EFFECT_BEFORE）时被停用的比例。
   只报告形状：不复验时误用条数等于改版后的全部条数；复验越频繁误用越少；
   每组 30 条只能可靠抓住大的反转；support 规则误用更少，但从未改版时也更常误停。

B. 外部虚假互动对自有随机对照的污染（对应 TikTok 2024 与 2026 年 USDS 报告中大量被拦截与移除的
   假点赞与假关注、Instagram 2018 移除第三方应用的不实互动、Weerasinghe 等 2020 互助群的互动来自真人、
   De Cristofaro 等 2014 刷赞农场有的模仿正常用户）
   每组 N_PER_GROUP 条视频，真实反应 g = d·T + u（u ~ N(0, 1)）。两个后台指标：
     观看类  y_watch = g + N(0, NOISE_SD)            （如平均观看时长、完整看完比例的对数，不受刷赞影响）
     互动类  y_like  = g + N(0, NOISE_SD) + C        （如点赞/观看的对数）
   每条视频以概率 p_contam 被外部注入假互动，C = log(1 + F)，F ~ exp(N(FAKE_MU, FAKE_SD))；否则 C = 0。
   注入与分组无关（不是处理造成的）。比较 5% 水平的拒绝率：
     watch        观看类指标；
     like         互动类指标；
     like_flag    互动类指标，先剔除 S-02 规则标记的视频（样本内互动类百分位 ≥ FLAG_LIKE_PCT
                  且观看类百分位 ≤ FLAG_WATCH_PCT）。
   只报告形状：污染不改变观看类指标的功效，互动类指标的功效随污染概率下降；按规则剔除只能挽回一部分。
"""
from __future__ import annotations

import math
import random
import statistics

# ---------- 共用 ----------
N_PER_GROUP = 30            # 全项目统一的每组样本量下限（WO-04 教训）
Z95 = 1.959963984540054

# ---------- A：对抗失效与到期复验 ----------
N_POSTS = 300
EFFECT_BEFORE = 0.5
PATCH_LO = 60
PATCH_HI = 240

# ---------- B：外部虚假互动的污染 ----------
NOISE_SD = 0.5
FAKE_MU = 0.0
FAKE_SD = 1.0
FLAG_LIKE_PCT = 0.95
FLAG_WATCH_PCT = 0.50


def diff_ci(a: list[float], b: list[float]) -> tuple[float, float, float]:
    """b − a 的差与正态近似 95% 区间（Welch 标准误）。"""
    d = statistics.fmean(b) - statistics.fmean(a)
    se = math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))
    return d, d - Z95 * se, d + Z95 * se


def decay_retest(seed: int, retest_every: int | None, effect_after: float = -0.5,
                 rule: str = "refute", patched: bool = True,
                 n_posts: int = N_POSTS, n_per_group: int = N_PER_GROUP) -> dict:
    """一次账号轨迹。返回改版点、改版后误用条数、是否被停用、停用时点。"""
    if rule not in ("refute", "support"):
        raise ValueError(rule)
    rng = random.Random(seed)
    patch_at = rng.randint(PATCH_LO, PATCH_HI) if patched else n_posts + 1
    adopted = True
    in_window = False
    ctrl: list[float] = []
    trt: list[float] = []
    harmful = 0
    stopped_at = None
    for t in range(n_posts):
        eff = EFFECT_BEFORE if t < patch_at else effect_after
        if adopted and not in_window and retest_every and t > 0 and t % retest_every == 0:
            in_window, ctrl, trt = True, [], []
        if in_window:
            treat = rng.random() < 0.5
        else:
            treat = adopted
        y = (eff if treat else 0.0) + rng.gauss(0.0, 1.0)
        if treat and t >= patch_at:
            harmful += 1
        if in_window:
            (trt if treat else ctrl).append(y)
            if len(trt) >= n_per_group and len(ctrl) >= n_per_group:
                _, lo, hi = diff_ci(ctrl, trt)
                in_window = False
                keep = (hi >= 0) if rule == "refute" else (lo > 0)
                if not keep:
                    adopted = False
                    stopped_at = t
    return {"patch_at": patch_at, "harmful_uses": harmful, "stopped": not adopted, "stopped_at": stopped_at}


def summarize_decay(seed: int, retest_every: int | None, reps: int = 1000, **kw) -> dict:
    rng = random.Random(seed)
    runs = [decay_retest(rng.randrange(1 << 30), retest_every, **kw) for _ in range(reps)]
    return {
        "mean_harmful": statistics.fmean(r["harmful_uses"] for r in runs),
        "stop_rate": statistics.fmean(1.0 if r["stopped"] else 0.0 for r in runs),
        "mean_after_patch": statistics.fmean(max(0, N_POSTS - r["patch_at"]) for r in runs),
    }


def _pct_ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    for r, i in enumerate(order):
        ranks[i] = (r + 1) / len(xs)
    return ranks


def contamination_trial(rng: random.Random, d: float, p_contam: float,
                        n_per_group: int = N_PER_GROUP, fake_mu: float = FAKE_MU) -> dict:
    """一次随机对照：返回三种口径是否在 5% 水平拒绝零假设（双侧）。"""
    rows = []
    for treat in [0] * n_per_group + [1] * n_per_group:
        g = d * treat + rng.gauss(0.0, 1.0)
        c = 0.0
        if rng.random() < p_contam:
            c = math.log1p(math.exp(rng.gauss(fake_mu, FAKE_SD)))
        rows.append((treat, g + rng.gauss(0.0, NOISE_SD), g + rng.gauss(0.0, NOISE_SD) + c, c > 0))

    def reject(metric_idx: int, keep: list[bool]) -> bool:
        a = [r[metric_idx] for r, k in zip(rows, keep) if k and r[0] == 0]
        b = [r[metric_idx] for r, k in zip(rows, keep) if k and r[0] == 1]
        if len(a) < 3 or len(b) < 3:
            return False
        _, lo, hi = diff_ci(a, b)
        return lo > 0 or hi < 0

    all_keep = [True] * len(rows)
    like_r = _pct_ranks([r[2] for r in rows])
    watch_r = _pct_ranks([r[1] for r in rows])
    flag_keep = [not (lr >= FLAG_LIKE_PCT and wr <= FLAG_WATCH_PCT) for lr, wr in zip(like_r, watch_r)]
    n_contam = sum(r[3] for r in rows)
    caught = sum(1 for r, k in zip(rows, flag_keep) if r[3] and not k)
    return {
        "watch": reject(1, all_keep),
        "like": reject(2, all_keep),
        "like_flag": reject(2, flag_keep),
        "n_contam": n_contam,
        "caught": caught,
        "n_flagged": sum(1 for k in flag_keep if not k),
    }


def summarize_contamination(seed: int, d: float, p_contam: float, reps: int = 2000,
                            fake_mu: float = FAKE_MU) -> dict:
    rng = random.Random(seed)
    res = [contamination_trial(rng, d, p_contam, fake_mu=fake_mu) for _ in range(reps)]
    tot_contam = sum(r["n_contam"] for r in res)
    return {
        "watch": statistics.fmean(1.0 if r["watch"] else 0.0 for r in res),
        "like": statistics.fmean(1.0 if r["like"] else 0.0 for r in res),
        "like_flag": statistics.fmean(1.0 if r["like_flag"] else 0.0 for r in res),
        "catch_rate": (sum(r["caught"] for r in res) / tot_contam) if tot_contam else None,
        "mean_flagged": statistics.fmean(r["n_flagged"] for r in res),
    }


def main() -> None:
    seeds = (11, 12, 13, 14)
    print("A. 对抗失效与到期复验（改版后作用 -0.5，每组 30 条，每种子 1000 条轨迹）")
    for every in (None, 100, 50):
        for rule in ("refute", "support"):
            if every is None and rule == "support":
                continue
            hs = [summarize_decay(s, every, rule=rule)["mean_harmful"] for s in seeds]
            fs = [summarize_decay(s, every, rule=rule, patched=False)["stop_rate"] for s in seeds]
            ap = [summarize_decay(s, every, rule=rule)["mean_after_patch"] for s in seeds]
            print(f"  复验间隔={every} 规则={rule}: 改版后误用 {min(hs):.1f}–{max(hs):.1f} 条"
                  f"（改版后共 {min(ap):.1f}–{max(ap):.1f} 条），未改版时误停 {min(fs):.3f}–{max(fs):.3f}")
    for eff in (-0.2, -1.0):
        hs = [summarize_decay(s, 50, effect_after=eff)["mean_harmful"] for s in seeds]
        print(f"  复验间隔=50 refute 改版后作用 {eff}: 误用 {min(hs):.1f}–{max(hs):.1f} 条")
    print("B. 外部虚假互动对随机对照的污染（每组 30 条，每种子 2000 次）")
    for d, p, fm in ((0.0, 0.0, FAKE_MU), (0.0, 0.3, FAKE_MU), (0.5, 0.0, FAKE_MU), (0.5, 0.1, FAKE_MU),
                     (0.5, 0.3, FAKE_MU), (0.0, 0.3, 1.5), (0.5, 0.3, 1.5)):
        if True:
            rs = [summarize_contamination(s, d, p, fake_mu=fm) for s in seeds]
            def rng_(k):
                v = [r[k] for r in rs]
                return f"{min(v):.3f}–{max(v):.3f}"
            cr = [r["catch_rate"] for r in rs if r["catch_rate"] is not None]
            crs = f"{min(cr):.2f}–{max(cr):.2f}" if cr else "无"
            print(f"  d={d} 污染={p} 假互动对数均值={fm}: 观看类 {rng_('watch')} 互动类 {rng_('like')} "
                  f"剔除后互动类 {rng_('like_flag')} 被污染视频中被标记 {crs}")


if __name__ == "__main__":
    main()
