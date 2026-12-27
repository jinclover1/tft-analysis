"""
TFT output curve (ID-VD, VG 별) 플로팅 + 간단한 분석

입력 형식: CSV, 열 이름 VD(V), ID(A), VG(V), IG(A) (Rds(ohm) 등 다른 열은 무시)
    한 파일 안에 VG 값별로 VD sweep 이 이어서 들어 있는 형식

사용법:
    python plot_output.py <csv 파일 또는 폴더> [출력 폴더]
    예) python plot_output.py data_output figures

결과 (파일마다):
    <이름>_output.png : (1) ID-VD 선형  (2) |ID|-VD 로그  (3) |IG|-VD (게이트 누설 확인)
    화면 출력        : VG 별 채널 저항 Ron(VD=0 근처 기울기), |VD|=최대 에서 ID, IG/ID 비
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


def load_output(path):
    """CSV 를 읽어 VD, ID, VG, IG 열로 정리.
    장비마다 열 이름이 'VD(V)' 처럼 단위가 붙어 있어서, 괄호 앞 이름만 보고 찾음."""
    df = pd.read_csv(path)
    df.columns = [c.split("(")[0].strip() for c in df.columns]   # "VD(V)" -> "VD"
    cols = [c for c in ("VD", "ID", "VG", "IG") if c in df.columns]
    df = df[cols].dropna()
    # VG 는 장비 오차로 -2.67e-06 처럼 0 이 아닌 값이 찍힐 수 있음 -> 0.1 V 단위로 반올림해서 그룹 이름으로 사용
    df["VG_set"] = df["VG"].round(1) + 0.0     # + 0.0 은 -0.0 을 0.0 으로 바꾸기 위함
    return df


def on_resistance(vd, idd, window=0.1):
    """VD = 0 근처(|VD| <= window) 의 ID-VD 직선 기울기 = 채널 전도도 g.  Ron = 1/g.
    선형 영역에서 g = mu*Ci*(W/L)*(VG - VTH) 이므로, VG 별 g 를 비교하면 채널이 얼마나 잘 켜지는지 볼 수 있음."""
    m = np.abs(vd) <= window
    if m.sum() < 3:
        return np.nan, np.nan
    g, _ = np.polyfit(vd[m], idd[m], 1)
    return g, (1 / g if g > 0 else np.nan)


def plot_one(path, outdir):
    df = load_output(path)
    name = Path(path).stem
    vgs = sorted(df["VG_set"].unique())
    has_ig = "IG" in df.columns

    fig, axes = plt.subplots(1, 3 if has_ig else 2, figsize=(16 if has_ig else 11, 4.6))
    cmap = plt.get_cmap("viridis")
    rows = []
    for k, vg in enumerate(vgs):
        d = df[df["VG_set"] == vg].sort_values("VD")
        vd, idd = d["VD"].to_numpy(), d["ID"].to_numpy()
        c = cmap(k / max(len(vgs) - 1, 1))
        lab = f"VG = {vg:g} V"
        axes[0].plot(vd, idd, ".-", color=c, ms=3, lw=1, label=lab)
        axes[1].semilogy(vd, np.abs(idd), ".-", color=c, ms=3, lw=1, label=lab)
        if has_ig:
            axes[2].semilogy(vd, np.abs(d["IG"].to_numpy()), ".-", color=c, ms=3, lw=1, label=lab)

        # 표에 쓸 값
        g, ron = on_resistance(vd, idd)
        i_max = np.argmax(np.abs(vd))                        # |VD| 가 가장 큰 점
        row = {"VG [V]": vg, "g @VD~0 [S]": g, "Ron [ohm]": ron,
               "VD_max [V]": vd[i_max], "|ID| @VD_max [A]": abs(idd[i_max])}
        if has_ig:
            ig_typ = np.median(np.abs(d["IG"].to_numpy()))   # 게이트 전류 대표값 (중앙값)
            row["|IG| median [A]"] = ig_typ
            # IG/ID: 1 에 가깝거나 크면 측정된 ID 가 사실상 게이트 누설/노이즈라는 뜻
            row["IG/ID @VD_max"] = ig_typ / abs(idd[i_max])
        rows.append(row)

    axes[0].set_ylabel("$I_D$ (A)")
    axes[0].set_title("Output (linear)")
    axes[0].axhline(0, color="gray", lw=0.5)
    axes[0].axvline(0, color="gray", lw=0.5)
    axes[1].set_ylabel("|$I_D$| (A)")
    axes[1].set_title("Output (log)")
    if has_ig:
        axes[2].set_ylabel("|$I_G$| (A)")
        axes[2].set_title("Gate leakage")
    for ax in axes:
        ax.set_xlabel("$V_D$ (V)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.suptitle(name, x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    out = Path(outdir) / f"{name}_output.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print("saved:", out)

    table = pd.DataFrame(rows)
    with pd.option_context("display.width", 200, "display.float_format", "{:.3g}".format):
        print(table.to_string(index=False))
    return table


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = Path(sys.argv[1])
    outdir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("figures")
    outdir.mkdir(parents=True, exist_ok=True)
    files = sorted(src.glob("*.csv")) if src.is_dir() else [src]
    for f in files:
        print(f"\n=== {f.name} ===")
        plot_one(f, outdir)


if __name__ == "__main__":
    main()
