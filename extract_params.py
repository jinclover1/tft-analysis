"""
TFT 전기적 파라미터 추출 (transfer curve, 선형 영역 측정용)

추출 항목
    - 이동도 mu_lin  : 방법 1 (수치 미분 gm 의 최대값), 방법 2 (선형 구간 직선 피팅)
    - 문턱전압 VTH   : ppt 방식 (sqrt|ID| 접선의 x절편) + 비교용 선형 외삽법
    - SS             : 노이즈 바닥을 뺀 구간의 최소값 + VTH 근처 값
    - Ion / Ioff
    - 히스테리시스 dVTH (reverse - forward)
    - 결함 지표: 계면 트랩 밀도 Dit(SS 로부터), 갇힌 전하 dN(dVTH 로부터),
                 이동도 감소율, OFF 노이즈 바닥, 측정 시작 과도전류 경고

사용법
    python extract_params.py <xls 파일 또는 폴더> [출력 폴더]
    예) python extract_params.py data results

결과
    <출력 폴더>/results.csv                       : 파일 x sweep 별 추출값 표
    <출력 폴더>/<이름>_<sweep>_params.png         : 조교님 결과 ppt 와 같은 3패널 그림
    reference_ppt.csv 가 있으면 ppt 예시값과 비교표도 화면에 출력

소자 정보(L, W, Ci, p/n)는 devices.yaml 에서 읽음.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import yaml
import warnings

# n형 OFF 구간처럼 |ID| 가 거의 0 인 곳의 직선 피팅 경고는 결과에 영향이 없어서 숨김
warnings.filterwarnings("ignore", category=np.exceptions.RankWarning)

# 데이터 읽기 / sweep 분리는 플로팅 코드와 같은 함수를 재사용
from plot_transfer import load_transfer, split_sweep, split_by_vd, is_transfer


# ============================================================
# 분석 옵션 (기준을 바꿔 보고 싶으면 여기 숫자만 바꾸면 됨)
# ============================================================

# 미분 방식
#   "ppt"     : 조교님 ppt 식 그대로 slope = (y_n - y_{n-1}) / (x_n - x_{n-1})  (후진 차분)
#   "central" : 양옆 점을 쓰는 중앙 차분 (np.gradient). 노이즈에 조금 더 강함
DIFF_METHOD = "ppt"

# OFF 노이즈 바닥 기준: |ID| 가 (노이즈 바닥 x 이 값) 보다 큰 점만 "유효한 구간"으로 봄
#   -> 이동도 최대값 / SS 최소값을 찾을 때 OFF 노이즈가 튀는 점을 걸러냄
#   노이즈 바닥 = 가장 작은 NOISE_FLOOR_POINTS 개 |ID| 의 중앙값
#   (최솟값 한 점은 우연히 아주 작게 찍힌 점일 수 있어서 중앙값을 씀)
NOISE_FLOOR_FACTOR = 10
NOISE_FLOOR_POINTS = 15

# 이동도 곡선 이동평균 점 수 (1 이면 스무딩 안 함)
#   수치 미분은 인접한 두 점만 보기 때문에 측정 노이즈 한 점에 이동도가 크게 튐.
#   최대값을 찾을 때 이 튀는 점이 뽑히지 않도록 이동도 곡선을 N점 이동 중앙값으로 다듬은 뒤 최대값을 찾음.
#   (원래 곡선도 그림에 같이 그려서 비교 가능)
MU_SMOOTH_POINTS = 5

# 방법 2 (기울기 피팅) 구간: gm 이 (최대 gm x 이 값) 이상인 연속 구간을 직선 피팅
FIT_GM_FRACTION = 0.8

# VTH 접선: 이동도 최대인 VG 를 중심으로 +- 이 폭(V) 안의 점들로 sqrt|ID| 를 직선 피팅
#   (ppt 결과에서 Origin 으로 몇 점을 피팅한 것과 비슷하게 하기 위함)
VTH_FIT_HALF_WIDTH = 2.0

# Ioff 정의 (2026-12-28 민감도 실험으로 "median_low" 로 결정)
#   "median_low": 가장 작은 NOISE_FLOOR_POINTS(15)개 |ID| 의 중앙값  <- 기본값
#                 SS 에서 쓰는 노이즈 바닥과 같은 정의라 일관됨. 노이즈로 우연히 낮게 찍힌 점에 안 끌려감.
#   "min"       : 최솟값 한 점. 튀는 점을 골라 On/Off 를 최대 ~9배 과대평가했음 (Sample 1)
#   "mean_low"  : 가장 작은 10개 점의 평균
IOFF_METHOD = "median_low"

# 측정 시작 과도전류 판정: forward 첫 점들과, 같은 VG 로 돌아온 reverse 마지막 점들의 |ID| 비가
#   이 값보다 크면 "시작 과도전류" 로 표시 (전압을 처음 걸 때의 충전 전류. 소자 불량이 아님)
TRANSIENT_POINTS = 3
TRANSIENT_RATIO = 5


# ============================================================
# 물리 상수
# ============================================================
Q = 1.602e-19            # 기본 전하량 (C)
KT_LN10 = 0.0596         # (kT/q)·ln10 at 300 K (V/dec) = SS 의 이론적 하한 (약 60 mV/dec)


# ============================================================
# 1. 소자 정보 읽기
# ============================================================
def load_device_info(name, yaml_path):
    """devices.yaml 에서 파일 이름(name)에 해당하는 L, W, Ci, type 을 가져옴.
    없으면 default 값을 씀."""
    with open(yaml_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    info = dict(cfg["default"])                      # 기본값을 먼저 깔고
    info.update(cfg.get("devices", {}).get(name, {}))  # 파일별 값으로 덮어씀
    return info


# ============================================================
# 2. 미분 도우미
# ============================================================
def derivative(x, y, method=DIFF_METHOD):
    """dy/dx 를 계산. x 는 오름차순이어야 함.
    결과 배열 길이는 x 와 같게 맞춤 (ppt 방식은 첫 점을 NaN 으로)."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if method == "central":
        return np.gradient(y, x)
    d = np.full_like(y, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):   # 0 으로 나눔 경고 숨김
        d[1:] = np.diff(y) / np.diff(x)              # (y_n - y_{n-1}) / (x_n - x_{n-1})
    return d


# ============================================================
# 3. sweep 하나에서 파라미터 추출
# ============================================================
def extract_sweep(sweep, dev):
    """sweep: GateV, ABSID, DrainV 열을 가진 DataFrame (forward 또는 reverse 한쪽)
    dev  : load_device_info() 결과
    반환 : 추출값 dict + 그림용 중간 계산값 dict"""

    # --- 3-0. 준비 ---------------------------------------------------------
    # 이중 sweep 의 반환점(예: -40 V)은 두 번 측정되어 같은 VG 가 겹칠 수 있음
    #   -> 같은 VG 가 있으면 나중 측정값만 남김 (안 그러면 미분할 때 0 으로 나눔)
    # 그리고 미분하려면 VG 가 오름차순이어야 해서 정렬
    s = (sweep.drop_duplicates("GateV", keep="last")
              .sort_values("GateV").reset_index(drop=True))
    vg = s["GateV"].to_numpy()
    idd = s["ABSID"].to_numpy()                      # |ID|
    vd = abs(s["DrainV"].iloc[0])                    # |VD| (p형은 VD 가 음수라 절댓값)

    # ON 방향 부호: n형은 VG 가 커질수록 ON (+1), p형은 VG 가 작아질수록 ON (-1)
    #   -> 이 부호를 곱하면 n/p 상관없이 "ON 쪽으로 갈수록 양수"인 gm 을 얻음
    sign = 1 if dev["type"] == "n" else -1

    # 단위 변환:  mu [cm^2/Vs] = L / (W * Ci * |VD|) * gm
    #   L/W 는 비율이라 um 그대로 써도 됨, Ci 는 nF/cm^2 -> F/cm^2 로 바꿔야 함
    ci = dev["Ci"] * 1e-9                            # F/cm^2
    k = dev["L"] / (dev["W"] * ci * vd)              # mu = k * gm

    # --- 3-1. Ion, Ioff ----------------------------------------------------
    # Ion : ON 쪽 끝 VG 에서의 |ID|  (p형이면 가장 음의 VG, n형이면 가장 양의 VG)
    ion = idd[np.argmax(sign * vg)]
    # Ioff: OFF 영역 전류
    if IOFF_METHOD == "median_low":
        ioff = np.median(np.sort(idd)[:NOISE_FLOOR_POINTS])
    elif IOFF_METHOD == "mean_low":
        ioff = np.mean(np.sort(idd)[:10])
    else:
        ioff = idd.min()
    on_off = ion / ioff

    # 노이즈 바닥보다 확실히 큰 점만 "유효" 로 표시 (이동도·SS 최대/최소 찾을 때 사용)
    noise_floor = np.median(np.sort(idd)[:NOISE_FLOOR_POINTS])
    valid = idd > noise_floor * NOISE_FLOOR_FACTOR

    # --- 3-2. 이동도 방법 1: 수치적 해석 ------------------------------------
    gm = sign * derivative(vg, idd)                  # ON 방향 기준 transconductance (A/V)
    mu = k * gm                                      # VG 별 이동도 곡선 (cm^2/Vs)
    # N점 이동 중앙값 (center=True: 그 점 앞뒤 N점의 중앙값, 끝부분은 있는 점만)
    #   평균 대신 중앙값을 쓰는 이유: 한 점만 크게 튀는 노이즈(spike)는 중앙값에서 완전히 무시됨
    mu_s = (pd.Series(mu).rolling(MU_SMOOTH_POINTS, center=True, min_periods=1)
              .median().to_numpy())
    mu_search = np.where(valid, mu_s, np.nan)        # 노이즈 구간은 최대값 후보에서 제외
    i_mu = int(np.nanargmax(mu_search))              # 이동도 최대인 점의 index
    mu1, vg_mu1 = mu_s[i_mu], vg[i_mu]               # 스무딩된 곡선의 최대값

    # --- 3-3. 이동도 방법 2: 기울기 피팅 ------------------------------------
    # 이동도(=gm) 최대점에서 좌우로 넓혀 가며 (스무딩된) 이동도가 최대값의 FIT_GM_FRACTION 이상인
    # 연속 구간을 찾음  = |ID|-VG 선형 그래프에서 "직선에 가깝게 증가하는 영역"
    thr = FIT_GM_FRACTION * mu_s[i_mu]
    lo = hi = i_mu
    while lo - 1 >= 0 and mu_s[lo - 1] >= thr:
        lo -= 1
    while hi + 1 < len(vg) and mu_s[hi + 1] >= thr:
        hi += 1
    if hi - lo < 2:                                  # 점이 너무 적으면 양옆 1점씩 강제로 포함
        lo, hi = max(i_mu - 1, 0), min(i_mu + 1, len(vg) - 1)
    slope2, icpt2 = np.polyfit(vg[lo:hi + 1], idd[lo:hi + 1], 1)   # |ID| = slope*VG + b
    mu2 = k * abs(slope2)
    fit2_range = (vg[lo], vg[hi])

    # --- 3-4. VTH (ppt 방식): sqrt|ID| 접선의 x절편 -------------------------
    # 이동도 최대인 VG 주변 +-VTH_FIT_HALF_WIDTH 범위의 sqrt|ID| 를 직선 피팅 -> x절편
    sq = np.sqrt(idd)
    m = np.abs(vg - vg_mu1) <= VTH_FIT_HALF_WIDTH
    a_sq, b_sq = np.polyfit(vg[m], sq[m], 1)         # sqrt|ID| = a*VG + b
    vth_sqrt = -b_sq / a_sq                          # x절편: a*VG + b = 0

    # --- 3-5. VTH (비교용): 선형 외삽법 -------------------------------------
    # gm 최대점에서 |ID|-VG 에 접선을 긋고 x절편을 구한 뒤, 선형영역 보정 VD/2 를 적용
    #   ID = k'(VG - VTH - VD/2) VD  ->  x절편 = VTH + VD/2  ->  VTH = x절편 - VD/2
    #   (p형은 VD 가 음수라 부호가 반대: VTH = x절편 + |VD|/2)
    #   접선 기울기는 스무딩된 이동도에서 되돌린 gm 을 사용 (gm = mu / k)
    gm_max = mu_s[i_mu] / k
    x_int = vg[i_mu] - sign * idd[i_mu] / gm_max
    vth_lin = x_int - sign * vd / 2

    # --- 3-6. SS ------------------------------------------------------------
    # SS = (d log10|ID| / dVG)^-1  [V/dec]
    #   ON 방향 부호를 곱해서 subthreshold 영역에서 양수가 나오게 함
    dlog = sign * derivative(vg, np.log10(idd))
    with np.errstate(divide="ignore"):
        ss = 1.0 / dlog
    # 유효 구간(노이즈 바닥 위) + 기울기가 양수인 점만 사용
    ss_ok = valid & (dlog > 0)
    ss_search = np.where(ss_ok, ss, np.nan)
    if np.all(np.isnan(ss_search)):
        ss_min, vg_ssmin = np.nan, np.nan
    else:
        i_ss = int(np.nanargmin(ss_search))
        ss_min, vg_ssmin = ss[i_ss], vg[i_ss]
    # VTH(ppt 방식)에 가장 가까운 유효 점의 SS  ("임계전압에서의 SS 가 정석" 이라는 ppt 설명)
    if np.any(ss_ok):
        cand = np.where(ss_ok)[0]
        i_vth = cand[np.argmin(np.abs(vg[cand] - vth_sqrt))]
        ss_at_vth = ss[i_vth]
    else:
        ss_at_vth = np.nan

    # 경고 메모: 이동도 최대가 측정 구간 끝(ON 쪽 끝 VG)에서 나오면, 실제 최대값은 측정 범위
    #   밖에 있을 수 있음 -> 이동도와 그 점에서 그은 VTH 둘 다 믿기 어려움
    notes = []
    if i_mu in (0, len(vg) - 1):
        notes.append("mu max at sweep edge")
    if not np.isnan(vg_ssmin) and abs(vg_ssmin - vth_sqrt) > 10:
        notes.append("SS_min far from VTH")

    # --- 3-7. 결함 지표 ------------------------------------------------------
    # (a) 계면 트랩 밀도 Dit (SS 로부터 어림)
    #     SS = (kT/q)·ln10·(1 + q·Dit/Ci)  ->  Dit = (Ci/q)·(SS/(kT/q·ln10) - 1)
    #     단위: Ci[F/cm^2]/q[C] = 1/(V·cm^2) = 1/(eV·cm^2)
    #     * 트랩을 전부 계면 탓으로 보고, 공핍층 커패시턴스를 무시한 "최대치" 어림값
    dit = ci / Q * (ss_min / KT_LN10 - 1) if not np.isnan(ss_min) else np.nan

    # (b) 이동도 감소율: ON 쪽 끝 VG 에서의 이동도 / 최대 이동도
    #     1 에 가까우면 이상적, 작을수록 게이트를 더 걸 때 이동도가 많이 떨어짐
    #     (접촉저항, 표면 산란 등의 신호)
    i_on = int(np.argmax(sign * vg))                 # ON 쪽 끝 점의 index
    mu_drop = mu_s[i_on] / mu_s[i_mu]

    # (c) 게이트 누설: 게이트 전류(IG) 열이 있을 때만
    #     OFF 전류가 |IG| 와 비슷하거나 작으면, 측정된 OFF 전류는 채널이 아니라 게이트 누설(또는 장비 한계)
    #     -> 이때 Ion/Ioff 와 SS 는 소자 본래 값보다 나쁘게(과소평가) 나옴
    # (d) 이동도가 ON 쪽 끝까지 거의 안 떨어지면(최대의 95% 이상) 측정 범위 안에서 최대값에 못 도달한 것
    #     -> 이동도 최대값 과소평가, 그 점에서 그은 sqrt 접선 VTH 도 부정확
    if mu_drop > 0.95 and "mu max at sweep edge" not in notes:
        notes.append("mu still rising at ON end")

    if "GateI" in s.columns:
        ig_med = float(np.median(np.abs(s["GateI"].to_numpy())))
        if ioff < 3 * ig_med:
            notes.append("Ioff limited by gate leakage")
    else:
        ig_med = np.nan

    result = {
        "mu1_max [cm2/Vs]": mu1,
        "mu1 @VG [V]": vg_mu1,
        "mu2_fit [cm2/Vs]": mu2,
        "mu2 fit range [V]": f"{fit2_range[0]:g}~{fit2_range[1]:g}",
        "VTH_sqrt [V]": vth_sqrt,
        "VTH_lin [V]": vth_lin,
        "SS_min [V/dec]": ss_min,
        "SS_min @VG [V]": vg_ssmin,
        "SS@VTH [V/dec]": ss_at_vth,
        "Ion [A]": ion,
        "Ioff [A]": ioff,
        "Ion/Ioff": on_off,
        "noise floor [A]": noise_floor,
        "|IG| median [A]": ig_med,
        "Dit_max [1/eVcm2]": dit,
        "mu(ON end)/mu_max": mu_drop,
        "note": "; ".join(notes),
    }
    # 그림 그릴 때 필요한 중간값
    detail = dict(vg=vg, idd=idd, mu=mu, mu_s=mu_s, ss=np.where(ss_ok, ss, np.nan), sq=sq,
                  i_mu=i_mu, vg_ssmin=vg_ssmin, ss_min=ss_min,
                  a_sq=a_sq, b_sq=b_sq, vth_sqrt=vth_sqrt, fit_mask=m)
    return result, detail


# ============================================================
# 4. 그림 (조교님 결과 ppt 와 같은 3패널 구성)
# ============================================================
def plot_params(name, sweep_name, r, d, outdir):
    vg, idd = d["vg"], d["idd"]
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.6))

    # (1) log|ID| + 이동도
    ax = axes[0]
    ax.semilogy(vg, idd, "k.-", ms=4, lw=0.8, label="|ID|")
    ax.set_ylabel("|$I_D$| (A)")
    ax2 = ax.twinx()
    ax2.plot(vg, d["mu"], "r.", ms=4, alpha=0.4, label="raw")          # 원래 이동도 (연하게)
    ax2.plot(vg, d["mu_s"], "r-", lw=1.5, label="smoothed")            # 이동 중앙값으로 다듬은 이동도
    ax2.plot(vg[d["i_mu"]], d["mu_s"][d["i_mu"]], "o", mfc="none", mec="g", ms=12, mew=2)
    ax2.set_ylim(0, 1.3 * np.nanmax(d["mu_s"]))                         # 튀는 점 때문에 축이 커지지 않게
    ax2.legend(loc="upper right", fontsize=8)
    ax2.set_ylabel("$\\mu_{lin}$ (cm$^2$/Vs)", color="r")
    ax.set_title(f"Max mobility = {r['mu1_max [cm2/Vs]']:.3g}\n@ VG = {r['mu1 @VG [V]']:g} V")

    # (2) log|ID| + SS
    ax = axes[1]
    ax.semilogy(vg, idd, "k.-", ms=4, lw=0.8)
    ax.set_ylabel("|$I_D$| (A)")
    ax2 = ax.twinx()
    ax2.plot(vg, d["ss"], "r.-", ms=4, lw=0.8)
    if not np.isnan(d["ss_min"]):
        ax2.plot(d["vg_ssmin"], d["ss_min"], "o", mfc="none", mec="g", ms=12, mew=2)
        # SS 축은 최솟값 근처가 보이도록 제한 (큰 값은 잘려 보임)
        ax2.set_ylim(0, max(5 * d["ss_min"], 1))
    ax2.set_ylabel("SS (V/dec)", color="r")
    ax.set_title(f"Min SS = {r['SS_min [V/dec]']:.3g} V/dec\n@ VG = {r['SS_min @VG [V]']:g} V")

    # (3) sqrt|ID| + 접선
    ax = axes[2]
    ax.plot(vg, d["sq"], "k.-", ms=4, lw=0.8)
    ax.plot(vg[d["fit_mask"]], d["sq"][d["fit_mask"]], "o", mfc="none", mec="orange", ms=8)
    xs = np.linspace(vg.min(), vg.max(), 200)
    line = d["a_sq"] * xs + d["b_sq"]
    keep = line >= 0
    ax.plot(xs[keep], line[keep], "r--", lw=1.2)
    ax.axvline(d["vth_sqrt"], color="gray", ls=":", lw=1)
    ax.set_ylabel("|$I_D$|$^{1/2}$ (A$^{1/2}$)")
    ax.set_ylim(bottom=0)
    ax.set_title(f"VTH = {r['VTH_sqrt [V]']:.3g} V\n(tangent @ VG = {r['mu1 @VG [V]']:g} V)")

    for ax in axes:
        ax.set_xlabel("$V_G$ (V)")
        ax.grid(alpha=0.3)
    fig.suptitle(f"{name}  [{sweep_name}]", x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    out = Path(outdir) / f"{name}_{sweep_name}_params.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)


# ============================================================
# 5. 파일 하나 처리: forward / reverse 각각 추출 + dVTH
# ============================================================
def analyze_file(path, yaml_path, outdir):
    name = Path(path).stem
    dev = load_device_info(name, yaml_path)
    df = load_transfer(path)
    groups = split_by_vd(df)                         # VD 를 바꿔 여러 번 측정했으면 VD 별로 따로 분석

    rows = []
    for vd, g in groups:
        fwd, rev = split_sweep(g)                    # 측정 순서상 앞쪽 = forward
        # 한 방향 sweep 이면 reverse 가 없음 -> forward 만 분석
        sweeps = [("forward", fwd)] + ([("reverse", rev)] if len(rev) > 5 else [])
        # VD 가 여러 개면 그림 파일 이름에 VD 를 붙여서 구분
        tag = f"{name}_VD{vd:+g}" if len(groups) > 1 else name

        vd_rows = []
        vth = {}
        for sweep_name, sweep in sweeps:
            r, d = extract_sweep(sweep, dev)
            plot_params(tag, sweep_name, r, d, outdir)
            vth[sweep_name] = r["VTH_sqrt [V]"]
            vd_rows.append({"file": name, "VD [V]": vd, "sweep": sweep_name, "type": dev["type"],
                            "L [um]": dev["L"], "W [um]": dev["W"], "Ci [nF/cm2]": dev["Ci"], **r})

        if "reverse" in vth:
            # 히스테리시스: reverse VTH - forward VTH (ppt 방식 VTH 기준)
            dvth = vth["reverse"] - vth["forward"]
            # 갇힌 전하 밀도 어림값: dN = Ci·|dVTH| / q  (cm^-2)
            #   VTH 가 dVTH 만큼 움직이려면 Ci·dVTH 만큼의 전하가 계면/절연막에 갇혀 있어야 함
            dn = dev["Ci"] * 1e-9 * abs(dvth) / Q

            # 측정 시작 과도전류 확인
            #   forward 는 OFF 쪽 VG 에서 시작하고 reverse 는 같은 VG 로 돌아와 끝남.
            #   같은 VG 인데 시작할 때만 전류가 훨씬 크면 -> 소자 특성이 아니라 처음 전압을 걸 때의 충전 전류
            n = TRANSIENT_POINTS
            start = fwd["ABSID"].to_numpy()[:n].mean()
            end = rev["ABSID"].to_numpy()[-n:].mean()
            ratio = start / end
        else:
            dvth = dn = ratio = np.nan               # 한 방향 sweep 은 히스테리시스를 알 수 없음

        for row in vd_rows:
            row["dVTH (rev-fwd) [V]"] = dvth
            row["trapped charge dN [1/cm2]"] = dn
            row["start/end |ID| ratio"] = ratio
            if ratio > TRANSIENT_RATIO:
                row["note"] = "; ".join(x for x in (row["note"], "start transient (not device)") if x)
        rows += vd_rows
    return rows


# ============================================================
# 6. ppt 예시값과 비교 (reference_ppt.csv 가 있을 때만)
# ============================================================
def compare_with_ppt(res, ref_path):
    if not Path(ref_path).exists():
        return
    ref = pd.read_csv(ref_path, dtype={"file": str})
    f = res[res["sweep"] == "forward"].copy()
    f["file"] = f["file"].astype(str)
    cmp = ref.merge(f[["file", "mu1_max [cm2/Vs]", "mu2_fit [cm2/Vs]", "SS_min [V/dec]",
                       "SS@VTH [V/dec]", "VTH_sqrt [V]", "VTH_lin [V]", "Ion/Ioff"]],
                    on="file", how="inner")
    if cmp.empty:                                    # 분석한 파일 중 ppt 예시 파일이 없으면 생략
        return
    print("\n=== ppt 예시값 vs 이 코드 (forward sweep) ===")
    with pd.option_context("display.width", 200, "display.max_columns", 30,
                           "display.float_format", "{:.3g}".format):
        print(cmp.to_string(index=False))


# ============================================================
# main
# ============================================================
def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = Path(sys.argv[1])
    outdir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("results")
    outdir.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).resolve().parent
    yaml_path = here / "devices.yaml"

    files = (sorted(list(src.glob("*.xls*")) + list(src.glob("*.csv")))
             if src.is_dir() else [src])
    rows = []
    for fp in files:
        if not is_transfer(load_transfer(fp)):
            print("skip (output curve 파일 -> plot_output.py 사용):", fp.name)
            continue
        rows += analyze_file(fp, yaml_path, outdir)
        print("done:", fp.name)

    res = pd.DataFrame(rows)
    res.to_csv(outdir / "results.csv", index=False, encoding="utf-8-sig")  # 엑셀에서 한글 안 깨지게
    print("saved:", outdir / "results.csv")

    with pd.option_context("display.width", 200, "display.max_columns", 30,
                           "display.float_format", "{:.3g}".format):
        print(res[["file", "VD [V]", "sweep", "mu1_max [cm2/Vs]", "mu2_fit [cm2/Vs]", "VTH_sqrt [V]",
                   "VTH_lin [V]", "SS_min [V/dec]", "SS@VTH [V/dec]", "Ion/Ioff",
                   "dVTH (rev-fwd) [V]", "note"]].to_string(index=False))
        print("\n=== 결함 지표 (forward) ===")
        print(res[res["sweep"] == "forward"][["file", "VD [V]", "SS_min [V/dec]", "Dit_max [1/eVcm2]",
                   "dVTH (rev-fwd) [V]", "trapped charge dN [1/cm2]", "mu(ON end)/mu_max",
                   "noise floor [A]", "|IG| median [A]", "start/end |ID| ratio"]].to_string(index=False))

    compare_with_ppt(res, here / "reference_ppt.csv")


if __name__ == "__main__":
    main()
