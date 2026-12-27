# tft-analysis

TFT transfer curve 플로팅 / 파라미터 추출 연습용 코드 (Keithley 4200 `.xls` 내보내기 형식).

## 설치

```bash
pip install -r requirements.txt
```

## 사용법

측정 파일(`.xls`)을 `data/` 폴더에 넣고:

```bash
python plot_transfer.py data figures
```

- 파일마다 `figures/<이름>_transfer.png` 생성: log|ID|, linear |ID|, sqrt|ID| vs VG (forward / reverse sweep 구분)
- 파일이 2개 이상이면 전체 비교 그림 `figures/all_transfer_log.png` 추가
- 파일 하나만: `python plot_transfer.py data/1.xls figures`

## 파라미터 추출

```bash
python extract_params.py data results
```

- `results/results.csv`: 파일 × sweep(forward/reverse)별 이동도(방법 1·2), VTH(√ID 접선, 선형 외삽), SS(최소, VTH 근처), Ion/Ioff, ΔVTH, 경고 메모
- `results/<이름>_<sweep>_params.png`: log|ID|+이동도, log|ID|+SS, √|ID|+접선 3패널 (추출 지점 표시)
- 소자 정보(L, W, Ci, p/n)는 `devices.yaml` 에서 수정
- 계산 기준(미분 방식, 노이즈 바닥, 스무딩, 피팅 범위 등)은 `extract_params.py` 맨 위 "분석 옵션" 에서 수정
- `reference_ppt.csv` 가 있으면 조교님 ppt 예시값과 비교표를 같이 출력

## 입력 형식

`Data` 시트에 `GateV`, `DrainI`, `DrainV` 열이 있는 Keithley KTEI 내보내기 파일.
이중 sweep 은 VG 반환점에서 자동으로 forward / reverse 로 나눔.

## 주의

이 repo 는 public 이므로 측정 데이터(`data/`, `*.xls`)와 결과 그림(`figures/`)은 `.gitignore` 로 제외함.
