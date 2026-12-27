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

## Output curve

```bash
python plot_output.py data figures
```

- VG 별 ID–VD (선형/로그) + 게이트 전류 |IG| 그림, VG 별 채널 저항 Ron 표 출력
- 입력: `VD(V), ID(A), VG(V), IG(A)` 열이 있는 csv

## 입력 형식

- Keithley KTEI `.xls`: `Data` 시트에 `GateV`, `DrainI`, `DrainV` 열
- `.csv`: `VG(V), ID(A), VD(V), IG(A)` 형식 (괄호 안 단위는 무시)
- 이중 sweep 은 VG 반환점에서 forward / reverse 로 나누고, 한 방향 sweep 은 forward 만 분석
- 한 파일에 VD 를 바꿔 여러 번 측정했으면 VD 별로 따로 분석
- 폴더 안에 transfer 와 output 파일이 섞여 있어도 자동으로 구분 (output 은 `plot_output.py` 로)
- 새 소자는 `devices.yaml` 에 파일 이름(확장자 제외)으로 L, W, Ci, type 을 추가해야 함 (없으면 default = p형)

## 주의

이 repo 는 public 이므로 측정 데이터(`data/`, `*.xls`)와 결과 그림(`figures/`)은 `.gitignore` 로 제외함.
