"""
TFT transfer curve 플로팅 (Keithley 4200 .xls 내보내기 형식)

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
    """'Data' 시트에서 GateV, DrainI, DrainV 를 읽어 DataFrame 으로 반환."""
    # Keithley .xls 는 파일 구조가 약간 비표준이라 xlrd 가 "OLE2 inconsistency" 경고를 찍고,
    # 최신 pandas 는 xlrd 엔진이 곧 없어진다는 경고를 찍음. 둘 다 결과에는 영향 없어서 숨김.
    with open(os.devnull, "w") as devnull, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        df = pd.read_excel(path, sheet_name="Data", engine="xlrd",
                           engine_kwargs={"logfile": devnull})
    # Keithley 파일은 'Time' 열이 여러 개라 pandas 가 Time.1, Time.2 로 바꿈. 필요한 열만 씀.
    df = df[["GateV", "DrainI", "DrainV"]].dropna()
    df["ABSID"] = df["DrainI"].abs()
    return df.reset_index(drop=True)


def split_sweep(df):
    """이중 sweep 을 forward / reverse 로 나눔.
    VG 가 가장 멀리 간 지점(시작점에서 가장 먼 점)을 반환점으로 봄."""
    vg = df["GateV"].to_numpy()
    turn = int(np.argmax(np.abs(vg - vg[0])))
    fwd = df.iloc[: turn + 1]
    rev = df.iloc[turn:]
    return fwd, rev


def plot_one(path, outdir):
    df = load_transfer(path)
    fwd, rev = split_sweep(df)
    vd = df["DrainV"].iloc[0]
    name = Path(path).stem

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    panels = [
        ("log", lambda d: d["ABSID"], "|$I_D$| (A)"),
        ("linear", lambda d: d["ABSID"], "|$I_D$| (A)"),
        ("linear", lambda d: np.sqrt(d["ABSID"]), "|$I_D$|$^{1/2}$ (A$^{1/2}$)"),
    ]
    for ax, (scale, yfun, ylabel) in zip(axes, panels):
        ax.plot(fwd["GateV"], yfun(fwd), "o-", ms=3, lw=1, label="forward")
        ax.plot(rev["GateV"], yfun(rev), "s-", ms=3, lw=1, mfc="none", label="reverse")
        ax.set_yscale(scale)
        ax.set_xlabel("$V_G$ (V)")
        ax.set_ylabel(ylabel)
        ax.grid(alpha=0.3, which="both" if scale == "log" else "major")
        ax.legend(fontsize=9)
    axes[0].set_title("Transfer (log)")
    axes[1].set_title("Transfer (linear)")
    axes[2].set_title("sqrt|ID| vs VG")
    fig.suptitle(f"{name}   ($V_D$ = {vd:+.1f} V)")
    fig.tight_layout()

    out = Path(outdir) / f"{name}_transfer.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print("saved:", out)
    return name, df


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

    files = sorted(src.glob("*.xls*")) if src.is_dir() else [src]
    curves = [plot_one(f, outdir) for f in files]
    if len(curves) > 1:
        plot_overview(curves, outdir)


if __name__ == "__main__":
    main()
