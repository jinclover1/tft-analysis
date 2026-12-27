"""
TFT transfer curve 플로팅 (Keithley 4200 .xls 또는 VG/ID/VD/IG 열이 있는 .csv)

사용법:
    python plot_transfer.py <xls 파일 또는 폴더> [출력 폴더]

예:
    python plot_transfer.py "부트캠프 파라미터 추출 예시 데이터"
    python plot_transfer.py 1.xls figures

결과:
    파일마다 <이름>_transfer.png (log|ID|, linear |ID|, sqrt|ID| 3패널)
    폴더를 주면 전체 비교 그림 all_transfer_log.png 도 추가

필요 패키지:  pip install pandas xlrd matplotlib
(.xls 는 xlrd 가, .xlsx 는 openpyxl 이 필요)
"""
import os
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


def load_transfer(path):
    """측정 파일을 읽어 GateV, DrainI, DrainV (+ 있으면 GateI) 열로 통일한 DataFrame 반환.

    지원 형식
      - Keithley 4200 .xls  : 'Data' 시트, 열 이름 GateV / DrainI / DrainV
      - .csv                : 열 이름 VG(V) / ID(A) / VD(V) / IG(A) 같은 형식 (괄호 안 단위는 무시)
    """
    path = Path(path)
    if path.suffix.lower() == ".csv":
        df = pd.read_csv(path)
        df.columns = [c.split("(")[0].strip() for c in df.columns]     # "VG(V)" -> "VG"
        df = df.rename(columns={"VG": "GateV", "ID": "DrainI", "VD": "DrainV", "IG": "GateI"})
    else:
        # Keithley .xls 는 파일 구조가 약간 비표준이라 xlrd 가 "OLE2 inconsistency" 경고를 찍고,
        # 최신 pandas 는 xlrd 엔진이 곧 없어진다는 경고를 찍음. 둘 다 결과에는 영향 없어서 숨김.
        with open(os.devnull, "w") as devnull, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df = pd.read_excel(path, sheet_name="Data", engine="xlrd",
                               engine_kwargs={"logfile": devnull})
        # Keithley 파일은 'Time' 열이 여러 개라 pandas 가 Time.1, Time.2 로 바꿈. 필요한 열만 씀.
    cols = [c for c in ("GateV", "DrainI", "DrainV", "GateI") if c in df.columns]
    df = df[cols].dropna()
    df["ABSID"] = df["DrainI"].abs()
    return df.reset_index(drop=True)


def is_transfer(df):
    """transfer 측정인지 판단: VG 값 종류가 VD 값 종류보다 많으면 transfer (VG sweep),
    반대면 output (VD sweep). 폴더 안에 두 종류 파일이 섞여 있을 때 구분하는 용도."""
    return df["GateV"].round(1).nunique() > df["DrainV"].round(2).nunique()


def split_by_vd(df):
    """한 파일에 VD 를 바꿔 가며 여러 번 측정한 경우 VD 별로 나눔.
    반환: [(VD 값, 그 VD 의 DataFrame), ...]  (측정한 순서대로)
    VD 가 하나뿐이면 [(VD, df)] 하나만 반환."""
    vd_set = df["DrainV"].round(2)                   # 장비 오차(0.0999966 등)를 없애려고 반올림
    groups = []
    for vd in pd.unique(vd_set):
        groups.append((float(vd), df[vd_set == vd].reset_index(drop=True)))
    return groups


def split_sweep(df):
    """이중 sweep 을 forward / reverse 로 나눔.
    VG 가 가장 멀리 간 지점(시작점에서 가장 먼 점)을 반환점으로 봄.
    한 방향 sweep 이면(반환점 = 마지막 점) reverse 는 빈 DataFrame."""
    vg = df["GateV"].to_numpy()
    turn = int(np.argmax(np.abs(vg - vg[0])))
    fwd = df.iloc[: turn + 1]
    rev = df.iloc[turn:] if turn < len(df) - 1 else df.iloc[0:0]
    return fwd, rev


def plot_one(path, outdir):
    df = load_transfer(path)
    groups = split_by_vd(df)
    name = Path(path).stem
    has_ig = "GateI" in df.columns

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    panels = [
        ("log", lambda d: d["ABSID"], "|$I_D$| (A)"),
        ("linear", lambda d: d["ABSID"], "|$I_D$| (A)"),
        ("linear", lambda d: np.sqrt(d["ABSID"]), "|$I_D$|$^{1/2}$ (A$^{1/2}$)"),
    ]
    cmap = plt.get_cmap("tab10")
    for k, (vd, g) in enumerate(groups):
        fwd, rev = split_sweep(g)
        c = cmap(k % 10)
        tag = f"VD={vd:+g} V" if len(groups) > 1 else ""
        for ax, (scale, yfun, ylabel) in zip(axes, panels):
            ax.plot(fwd["GateV"], yfun(fwd), "o-", color=c, ms=2.5, lw=1,
                    label=f"{tag} forward".strip())
            if len(rev):
                ax.plot(rev["GateV"], yfun(rev), "s--", color=c, ms=2.5, lw=1, mfc="none",
                        label=f"{tag} reverse".strip())
        # 게이트 전류가 있으면 log 그림에 회색 점선으로 같이 표시 (OFF 전류가 게이트 누설인지 비교용)
        if has_ig:
            axes[0].plot(g["GateV"], g["GateI"].abs(), ":", color=c, lw=1, alpha=0.6,
                         label=f"{tag} |IG|".strip())
    for ax, (scale, _, ylabel) in zip(axes, panels):
        ax.set_yscale(scale)
        ax.set_xlabel("$V_G$ (V)")
        ax.set_ylabel(ylabel)
        ax.grid(alpha=0.3, which="both" if scale == "log" else "major")
        ax.legend(fontsize=8)
    axes[0].set_title("Transfer (log)")
    axes[1].set_title("Transfer (linear)")
    axes[2].set_title("sqrt|ID| vs VG")
    if len(groups) == 1:
        fig.suptitle(f"{name}   ($V_D$ = {groups[0][0]:+g} V)")
    else:
        fig.suptitle(name)
    fig.tight_layout()

    out = Path(outdir) / f"{name}_transfer.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print("saved:", out)
    return name, groups[0][1]                        # 비교 그림에는 첫 번째 VD 만 사용


def plot_overview(curves, outdir):
    """모든 파일의 log|ID|-VG 를 한 그림에 (forward 만)."""
    fig, ax = plt.subplots(figsize=(7, 5))
    for name, df in curves:
        fwd, _ = split_sweep(df)
        ax.plot(fwd["GateV"], fwd["ABSID"], "-", lw=1.5, label=name)
    ax.set_yscale("log")
    ax.set_xlabel("$V_G$ (V)")
    ax.set_ylabel("|$I_D$| (A)")
    ax.set_title("Transfer curves (forward sweep)")
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=9)
    fig.tight_layout()
    out = Path(outdir) / "all_transfer_log.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print("saved:", out)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    src = Path(sys.argv[1])
    outdir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("figures")
    outdir.mkdir(parents=True, exist_ok=True)

    files = (sorted(list(src.glob("*.xls*")) + list(src.glob("*.csv")))
             if src.is_dir() else [src])
    curves = []
    for f in files:
        if not is_transfer(load_transfer(f)):
            print("skip (output curve 파일 -> plot_output.py 사용):", f.name)
            continue
        curves.append(plot_one(f, outdir))
    if len(curves) > 1:
        plot_overview(curves, outdir)


if __name__ == "__main__":
    main()
