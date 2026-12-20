"""WO-14 仿真：议程设置与模因造风，只用标准库。

全部是机制推演。用户数、记忆长度、相似度上限、计数分布都是示意值，
不是对 TikTok / Instagram 真实数值的估计。所有对数都是自然对数。

A. 有限注意力下的模因竞争（对应 Weng 等 2012：竞争有限注意力与网络结构就能解释流行度的巨大差异，
   不需要假设想法的内在价值不同；Gleeson 等 2014：多模因竞争有限注意力把系统推向临界、流行度重尾）
   N_USERS 个用户，每人关注 FOLLOW 个随机他人；每人有一块长度 MEMORY 的"屏幕"（最近收到的帖子，
   超出就挤掉最旧的）。每一步随机一个用户发帖：以概率 mu 发新模因（质量 q 在 0 到 1 之间均匀抽取，
   equal_quality=True 时全部为 0.5），否则从自己屏幕上按质量加权挑一条转发。帖子进入其粉丝的屏幕。
   一条模因的流行度 = 它被发出的总次数（含首发）。报告：
     top_share        流行度最高的 1% 模因占全部发帖的份额（衡量重尾）；
     max_pop          最流行模因的发帖次数；
     share_single     只被发过 1 次（没人转）的模因比例；
     spearman_q       质量与流行度的 Spearman 相关（equal_quality=False 时）。
   只报告形状：质量完全相同时流行度也高度不均；新模因越多（mu 越大）、屏幕越短，
   质量与流行度的相关越弱。具体数值由 N_USERS、FOLLOW、MEMORY 与步数设定决定。

B. 跟风：忠实复刻还是加变化（对应 Coscia 2014：与其他模因越相似越不利；TikTok 官方把相似度检查
   与打断重复模式列为推荐的一部分，C-WO01-01、C-WO08-04；Shifman 2013 模因是"彼此知情地创作"的一组内容）
   一个趋势里有 n_copies 条忠实复刻（同一相似度桶）与 n_twists 条加了变化的版本（各自落在不同的桶）。
   推荐流对每个观看者每次会话最多展示同一桶的 CAP_PER_BUCKET 条（示意的相似度上限）。
   观看者对该趋势的兴趣：会话里最多看 SLOTS 条该趋势的内容。加了变化的版本被认出是"那个趋势"的概率是
   recog（< 1；认不出就不算这个趋势的观看）。新进入者的期望曝光 = 它被选进会话的概率。
   报告：新进入者做忠实复刻与做变化版的期望曝光之比，随 n_copies 增大的形状，以及盈亏平衡的 n_copies。
   这是设定的算术：只说明"复刻越多，单条复刻分到的越少；变化版的代价是识别率"这一形状，不是发现。

C. 怎样衡量"造风成功"：外部采用计数重尾时的检验口径（对应 Weng 等 2012、Gleeson 等 2014 的重尾流行度；
   Salganik 等 2006 社会影响下结果不可预测，C-WO12-03）
   每次发布一个可模仿的模板，14 天内别的账号使用该原声或模板的条数 n 服从零膨胀的泊松–对数正态：
   以概率 P_ZERO 完全没人用；否则 n ~ Poisson(exp(MU_LOG + SD_LOG·Z))。两种模板设计每组 N_PER_GROUP 次发布，
   处理组的 exp(...) 乘以 effect（effect = 1 为零假设）。比较三种主指标在 5% 水平的拒绝率：
     mean_t   原始计数的 Welch t 检验（正态近似）；
     log_t    log(1 + n) 的 Welch t 检验；
     binary   "至少 1 个外部采用"的两比例 z 检验。
   只报告形状：零假设下三者都接近名义水平；有真实作用时，原始均值的功效最低，log 与二分类更稳。
   具体功效由 P_ZERO、SD_LOG 与 effect 的设定决定。
"""
from __future__ import annotations

import math
import random
import statistics
from collections import deque

# ---------- A：有限注意力下的模因竞争 ----------
N_USERS = 300
FOLLOW = 10
MEMORY = 10
STEPS = 30000

# ---------- B：忠实复刻与加变化 ----------
CAP_PER_BUCKET = 2      # 每次会话同一相似度桶最多展示的条数（示意）
SLOTS = 3               # 每次会话最多看该趋势的条数（示意）
RECOG = 0.7             # 变化版被认出是该趋势的概率（示意）

# ---------- C：外部采用计数与检验口径 ----------
P_ZERO = 0.6
MU_LOG = 0.5
SD_LOG = 1.5
N_PER_GROUP = 30
Z_CRIT = 1.959963984540054


# ===================== A =====================

def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(x: list[float], y: list[float]) -> float:
    rx, ry = _ranks(x), _ranks(y)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return sxy / (sx * sy) if sx > 0 and sy > 0 else 0.0


def meme_competition(seed: int, mu: float = 0.2, memory: int = MEMORY,
                     equal_quality: bool = False, steps: int = STEPS,
                     n_users: int = N_USERS) -> dict:
    rng = random.Random(seed)
    followers = []
    for u in range(n_users):
        others = [v for v in range(n_users) if v != u]
        followers.append(rng.sample(others, FOLLOW))
    screens = [deque(maxlen=memory) for _ in range(n_users)]
    quality: list[float] = []
    pop: list[int] = []
    for _ in range(steps):
        u = rng.randrange(n_users)
        scr = screens[u]
        if not scr or rng.random() < mu:
            m = len(quality)
            quality.append(0.5 if equal_quality else rng.random())
            pop.append(0)
        else:
            items = list(scr)
            weights = [quality[i] + 1e-9 for i in items]
            m = rng.choices(items, weights=weights, k=1)[0]
        pop[m] += 1
        for v in followers[u]:
            screens[v].append(m)
    total = sum(pop)
    srt = sorted(pop, reverse=True)
    k = max(1, len(srt) // 100)
    out = {
        "n_memes": len(pop),
        "top_share": sum(srt[:k]) / total,
        "max_pop": srt[0],
        "share_single": sum(1 for p in pop if p == 1) / len(pop),
    }
    if not equal_quality:
        out["spearman_q"] = spearman(quality, [float(p) for p in pop])
    return out


# ===================== B =====================

def entrant_exposure(n_same_bucket: int, cap: int = CAP_PER_BUCKET, slots: int = SLOTS,
                     n_other_buckets: int = 0) -> float:
    """新进入者所在桶已有 n_same_bucket 条（不含自己）时，它被选进会话的期望概率。

    会话从各桶各取至多 cap 条（桶内均匀抽取），再在入选的候选中均匀取 slots 条。
    其他桶数 n_other_buckets 只用来决定入选候选的总数。
    """
    m = n_same_bucket + 1
    p_bucket = min(cap, m) / m
    candidates = min(cap, m) + cap * n_other_buckets
    p_slot = min(slots, candidates) / candidates
    return p_bucket * p_slot


def copy_vs_twist(n_copies: int, n_twists: int, recog: float = RECOG) -> dict:
    """新进入者做忠实复刻（进入复刻桶）或做变化版（单独一个桶）的期望有效曝光。"""
    copy_bucket_exists = 1 if n_copies > 0 else 0
    copy = entrant_exposure(n_copies, n_other_buckets=n_twists)
    twist = recog * entrant_exposure(0, n_other_buckets=n_twists + copy_bucket_exists)
    return {"copy": copy, "twist": twist, "ratio_copy_over_twist": copy / twist}


def copy_vs_twist_cap(n_copies: int, n_twists: int, recog: float, cap: int) -> dict:
    copy_bucket_exists = 1 if n_copies > 0 else 0
    copy = entrant_exposure(n_copies, cap=cap, n_other_buckets=n_twists)
    twist = recog * entrant_exposure(0, cap=cap, n_other_buckets=n_twists + copy_bucket_exists)
    return {"copy": copy, "twist": twist}


def breakeven_copies(n_twists: int = 2, recog: float = RECOG, max_n: int = 1000,
                     cap: int = CAP_PER_BUCKET) -> int | None:
    """复刻的期望曝光第一次低于变化版时的已有复刻条数。"""
    for n in range(0, max_n + 1):
        r = copy_vs_twist_cap(n, n_twists, recog, cap)
        if r["copy"] < r["twist"]:
            return n
    return None


# ===================== C =====================

def _poisson(rng: random.Random, lam: float) -> int:
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    l_exp = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        p *= rng.random()
        if p <= l_exp:
            return k
        k += 1


def adoption_count(rng: random.Random, effect: float = 1.0) -> int:
    if rng.random() < P_ZERO:
        return 0
    lam = effect * math.exp(MU_LOG + SD_LOG * rng.gauss(0.0, 1.0))
    return _poisson(rng, lam)


def _welch_reject(a: list[float], b: list[float]) -> bool:
    va, vb = statistics.variance(a), statistics.variance(b)
    se = math.sqrt(va / len(a) + vb / len(b))
    if se == 0:
        return False
    return abs(statistics.fmean(a) - statistics.fmean(b)) / se > Z_CRIT


def _prop_reject(xa: int, xb: int, n: int) -> bool:
    p = (xa + xb) / (2 * n)
    se = math.sqrt(p * (1 - p) * 2 / n)
    if se == 0:
        return False
    return abs(xa / n - xb / n) / se > Z_CRIT


def adoption_power(seed: int, effect: float = 1.0, n_per_group: int = N_PER_GROUP,
                   reps: int = 2000) -> dict:
    rng = random.Random(seed)
    hits = {"mean_t": 0, "log_t": 0, "binary": 0}
    any_share = []
    for _ in range(reps):
        ctrl = [adoption_count(rng, 1.0) for _ in range(n_per_group)]
        trt = [adoption_count(rng, effect) for _ in range(n_per_group)]
        hits["mean_t"] += _welch_reject([float(x) for x in trt], [float(x) for x in ctrl])
        hits["log_t"] += _welch_reject([math.log1p(x) for x in trt], [math.log1p(x) for x in ctrl])
        xa, xb = sum(1 for x in trt if x > 0), sum(1 for x in ctrl if x > 0)
        hits["binary"] += _prop_reject(xa, xb, n_per_group)
        any_share.append(xb / n_per_group)
    out = {k: v / reps for k, v in hits.items()}
    out["ctrl_share_any"] = statistics.fmean(any_share)
    return out


def main() -> None:
    seeds = [11, 12, 13, 14]
    print("A. 有限注意力下的模因竞争")
    for mu in (0.1, 0.4):
        for mem in (10, 3):
            rs = [meme_competition(s, mu=mu, memory=mem) for s in seeds]
            print(f"  mu={mu} memory={mem}: spearman_q "
                  f"{min(r['spearman_q'] for r in rs):.2f}–{max(r['spearman_q'] for r in rs):.2f}; "
                  f"top1% share {min(r['top_share'] for r in rs):.2f}–{max(r['top_share'] for r in rs):.2f}; "
                  f"single {min(r['share_single'] for r in rs):.2f}–{max(r['share_single'] for r in rs):.2f}")
    rs = [meme_competition(s, mu=0.1, equal_quality=True) for s in seeds]
    print(f"  equal quality mu=0.1: top1% share {min(r['top_share'] for r in rs):.2f}–"
          f"{max(r['top_share'] for r in rs):.2f}; max {min(r['max_pop'] for r in rs)}–"
          f"{max(r['max_pop'] for r in rs)}; single {min(r['share_single'] for r in rs):.2f}–"
          f"{max(r['share_single'] for r in rs):.2f}; n_memes {min(r['n_memes'] for r in rs)}–"
          f"{max(r['n_memes'] for r in rs)}")
    print("B. 忠实复刻与加变化")
    for n in (0, 1, 2, 5, 20, 100):
        r = copy_vs_twist(n, 2)
        print(f"  copies={n}: copy {r['copy']:.3f} twist {r['twist']:.3f} ratio {r['ratio_copy_over_twist']:.2f}")
    for cap in (1, 2, 3):
        for rec in (0.9, 0.7, 0.5, 0.3):
            print(f"  breakeven (cap={cap}, twists=2, recog={rec}): {breakeven_copies(2, rec, cap=cap)}")
    print("C. 外部采用计数的检验口径")
    for eff, n in ((1.0, 30), (3.0, 30), (10.0, 30), (3.0, 100)):
        rs = [adoption_power(s, eff, n_per_group=n) for s in seeds]
        for k in ("mean_t", "log_t", "binary"):
            print(f"  effect={eff} n={n} {k}: {min(r[k] for r in rs):.3f}–{max(r[k] for r in rs):.3f}")
        print(f"  effect={eff} ctrl share any: {min(r['ctrl_share_any'] for r in rs):.3f}–"
              f"{max(r['ctrl_share_any'] for r in rs):.3f}")


if __name__ == "__main__":
    main()
