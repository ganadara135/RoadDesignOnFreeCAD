# RoadDesignOnFreeCAD
Corridor style road design in FreeCAD such as Civil3D.
Operating FreeCAD version 1.0.2

아래는 지금까지 만든 **FreeCAD 기반 Corridor(코리더) 파이프라인**을, **영문용어(한글용어)** 형태로 “실무 흐름”대로 정리.
(현재 구현 방식: **Station 기반 단면 + Loft + Surface 비교 + Volume**)

---

## 0) Project Setup (프로젝트 준비)

* **Units / Document Units (문서 단위)**: mm 기준(권장)
* **Naming Convention (객체 명명 규칙)**

  * `CL_Alignment_2D`, `Stations`, `Existing_Profile`, `Design_Profile_PVI`, `CL_Alignment_3D`, `Sections`, `Corridor_Loft` 등

---

## 1) Terrain Surface Setup (지형면 준비)

* **Terrain / Existing Ground Surface, EG (기존지반 지형면)**

  * Mesh 또는 Surface/Shape 형태로 FreeCAD에 준비
  * 이후 “수직선 교차(Vertical line intersection)”로 Z 추출 가능해야 함

**Outputs**

* `Terrain` (지형 객체)

---

## 2) Horizontal Alignment (평면선형 / 평면 중심선)

* **Horizontal Alignment / Centerline 2D (평면 중심선)**

  * `CL_Alignment_2D` : XY 기반 Wire/Edge
  * 곡선/직선 포함 가능(Polyline/Arc 등)

**Outputs**

* `CL_Alignment_2D`

---

## 3) Stationing (측점 / 체인리지)

* **Stations / Chainage (측점 생성)**

  * 20m 간격 등 설계 기준 간격으로 측점 목록 생성
  * `Stations` 그룹에 `STA_0`, `STA_20000` … 같은 점 객체 생성

**Outputs**

* `Stations` (측점 그룹)

---

## 4) Existing Ground Profile Extraction (기존지반 종단 추출)

* **Existing Ground Profile, EG Profile (기존지반 종단)**

  * 각 Station의 XY에서 Terrain과 수직 교차하여 **EG Elevation** 획득
  * 종단도는 보통 **Station–Elevation (측점–표고)** 형태로 저장

**Outputs**

* `Existing_Profile` (Station–Elevation Wire)

---

## 5) Design Vertical Profile from CSV (계획 종단 생성 / CSV 기반)

* **Design Profile / Vertical Alignment (계획 종단 / 종단선형)**

  * `Design_PVI.csv` (PVI: Point of Vertical Intersection, 종단 교점) 기반
  * **Vertical Curve (수직곡선)** 포함하여 설계 종단 생성
  * “Stations 간격 그대로” 샘플링하여 Station 그리드에 맞춘 계획고 생성

**Outputs**

* `Design_Profile_PVI` (Station–Elevation Wire)

---

## 6) Profile Delta & Earthwork Summary (종단 차이 및 절·성토 요약)

* **Delta Profile (차이 종단)**

  * ΔZ(s) = Design(s) − Existing(s)
  * ΔZ > 0 : Fill (성토)
  * ΔZ < 0 : Cut (절토)

* **End-Area Summary (면적 기반 요약)**

  * 구간별 Fill/Cut 길이 및 면적 요약
  * CSV로 저장: `profile_delta_report.csv`

**Outputs**

* `Delta_Profile` (Station–ΔZ Wire)
* `profile_delta_report.csv`

---

## 7) 3D Alignment / 3D Centerline (3D 중심선 생성)

* **3D Centerline / 3D Alignment (3D 중심선)**

  * `CL_Alignment_2D`를 촘촘히 샘플링(SAMPLE_INTERVAL)
  * 샘플 누적거리 = Station
  * 각 Station에서 Design Profile의 Elevation을 보간하여 Z 부여
  * 결과: (X, Y, Z) Polyline Wire

**Outputs**

* `CL_Alignment_3D` (3D Wire/Edges → Sweep/Section 작업 가능)

---

## 8) Cross-Section Definition (단면 정의 / Assembly)

* **Assembly / Typical Section (표준 단면 / 어셈블리)**

  * 아주 단순 단면부터 시작(폭/두께만)
  * 향후: Lane, Shoulder, Ditch, Side slope 등 Subassembly 확장 가능

**Outputs**

* (파라미터 세트: 폭, 두께, 구배, 사면 등)

---

## 9) Section Generation at Stations (측점 단면 생성)

* **Cross Sections at Stations (측점별 단면 생성)**

  * 각 Station에서:

    * Tangent vector (접선 벡터)
    * Side vector / Normal (횡방향 벡터)
    * Section wire 생성
  * `Sections` 그룹에 `SEC_*`로 저장

**Outputs**

* `Sections` (단면 그룹)

---

## 10) Corridor Modeling by Loft (Loft 기반 코리더 모델 생성)

* **Corridor / Swept Surface / Lofted Solid (코리더 모델)**

  * Station 단면들을 station 순서로 정렬
  * Loft 실행하여 코리더 형상 생성
  * `Corridor_Loft`로 저장

**Outputs**

* `Corridor_Loft` (Solid 또는 Shell)

---

## 11) Surface Comparison & Volume (면 비교 및 토공량 / 체적)

### 11-A) Surface Sampling Method (표면 샘플링 방식)

* **FG vs EG Surface Comparison (계획면 vs 기존지반 비교)**

  * 각 Station에서 폭 방향으로 EG(지형고) 샘플링
  * FG(계획면)는 단면(폭/횡단구배)로 정의

### 11-B) End Area Volume (평균단면법 체적)

* **Average End Area Method (평균단면법)**

  * Station별 Cut/Fill Area (절·성토 단면적)
  * 인접 Station 구간에서 Volume 적분
  * CSV 저장: `earthwork_volume_report.csv`

### 11-C) Side Slope / Daylight (법면 및 데이라이트)

* **Side Slope (법면/사면)**

  * Fill slope / Cut slope (성토사면 / 절토사면) 적용
  * Daylight point (사면이 지형과 만나는 점) 탐색
  * 사면 포함 단면적 및 체적 계산
  * CSV 저장: `earthwork_with_slopes_report.csv`

**Outputs**

* `earthwork_volume_report.csv`
* `earthwork_with_slopes_report.csv`

---

# 전체 파이프라인 요약 (한 줄 버전)

**Terrain(EG) 준비 → Horizontal Alignment(평면선형) → Stations(측점) → EG Profile(기존지반 종단) → Design Profile(PVI CSV 기반 계획종단) → Delta Profile(차이 종단) → 3D Centerline(3D 중심선) → Assembly(단면) → Sections(측점 단면) → Loft Corridor(코리더) → Surface Comparison(면 비교) → Cut/Fill Volume(절·성토 체적, 법면 포함)**

---

향후 추가할 기능들,

* **Regions (구간별 단면/사면 파라미터 변경)**
* **Targets (사면 목표/경계선/지형 접점 제어)**
* **FG Surface Export (계획면 Surface 생성/추출)**

FreeCAD Workbench 로 확장하기


<img width="2290" height="1299" alt="Image" src="https://github.com/user-attachments/assets/12ad5842-7995-4f79-b5cd-a521a71f37eb" />


<img width="705" height="1114" alt="Image" src="https://github.com/user-attachments/assets/92012da3-a99f-4553-826c-dbb4e9997bab" />

<img width="753" height="1131" alt="Image" src="https://github.com/user-attachments/assets/1c64bd55-54b2-411f-a26a-206f6020c4b6" />

<img width="1371" height="453" alt="Image" src="https://github.com/user-attachments/assets/61fd6a37-a7d6-4509-baf1-dc3744b87a86" />

<img width="1812" height="467" alt="Image" src="https://github.com/user-attachments/assets/9c0d5016-c89e-4232-b9f9-1735885b43c2" />

<img width="1281" height="1239" alt="Image" src="https://github.com/user-attachments/assets/9b5670f9-8389-4416-b09b-b70cfea084e0" />





