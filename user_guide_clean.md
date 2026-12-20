# 波形预处理使用说明（Clean / Filter）

面向本软件工具栏「波形：原始 | 预处理」及 ECG / RESP / PPG 下拉。  
内容结合 **NeuroKit2** 官方文档（`ecg_clean` / `rsp_clean` / `ppg_clean`）与本仓库实现（`ecg_clean.md`、`neurokit2_helper.py`）。

更偏设计与分阶段落地的说明见 [`ecg_clean.md`](ecg_clean.md)。

---

## 1 快速上手

### 1.1 依赖

| 能力 | 依赖 | 安装 |
|------|------|------|
| Kit 基本 ECG 滤波（诊断/监护等） | `ecgdatakit` + `scipy` | 核心 `requirements.txt` |
| NeuroKit2 文献级清洗 | `neurokit2`（**可选**） | `pip install -r requirements-optional.txt` |

未装 NeuroKit2 时：Kit 预设仍可用；选 NK 项会提示安装。启动路径不强制 `import neurokit2`。

### 1.2 界面位置

```text
波形: ○原始  ●预处理
ECG:  [关闭 / --- Kit --- / 诊断… / --- NeuroKit2 --- / NK …]
RESP: [关闭 / NK Khodadad2018 / NK biosppy / NK Hampel]
PPG:  [关闭 / NK Elgendi / NK Nabian2018 / NK Langevin2021]
[参数…]
```

| 控件 | 作用 |
|------|------|
| **原始** | 全部通道显示打开时的 raw，忽略各组预设 |
| **预处理** | 按各组当前预设计算清洗视图（有计算时会弹出等待框） |
| **ECG / RESP / PPG** | 各组独立；同一组同时只激活一个预设（Kit **或** NK，不串联） |
| **参数…** | Kit 陷波/频带；NK 的 Hampel `threshold`、Nabian `heart_rate` |

### 1.3 推荐默认

| 场景 | 建议 |
|------|------|
| 日常回顾浏览 ECG | **监护**（Kit，0.67–40 Hz + 陷波） |
| 需要看 ST / 诊断形态 | **诊断**（Kit，0.05–150 Hz + 陷波） |
| 文献复现 / QRS 相关预处理 | ECG 下 **NeuroKit2** 对应 method |
| RESP 常规去噪 | **NK Khodadad2018** |
| RESP 仅去尖刺 | **NK Hampel**（干净信号可能几乎看不出变化） |
| PPG / PLETH 常规 | **NK Elgendi** |
| PPG 轻量低通 | **NK Nabian2018**（常几乎看不出变化） |

---

## 2 作用域与安全原则（必读）

1. **按信号类型隔离**  
   - ECG 算法（Kit 带通/陷波、`ecg_clean`）**只**作用于 ECG 导联。  
   - RESP / PPG（含 PLETH）使用各自的 `rsp_clean` / `ppg_clean`。  
   - **禁止**对 RESP/PLETH 套用诊断/监护等 ECG 频带。

2. **通道名自动分组**  
   例如 `RESP`→呼吸，`PLETH`/`PPG`→脉搏波；误标成 ECG 的非心电通道也会被旁路 ECG 滤波。

3. **原始可恢复**  
   磁盘上的 WFDB/TXT 不被改写；清洗只在显示/导出缓存层。

4. **显示与导出一致**  
   导出可选「原始」或「当前清洗视图」；元数据写入 `backend` / `method` / 参数。

5. **采样率**  
   一律使用通道真实 `fs`。截止频率须低于 Nyquist（\(fs/2\)）；Kit 会按 Nyquist 自动钳位高频。

---

## 3 ECGDataKit 基本预处理（非 NeuroKit2）

本软件「--- Kit ---」分区，不依赖 neurokit2。

| 显示名 | 功能概要 | 可调参数 |
|--------|----------|----------|
| 诊断 0.05–150 Hz | 诊断级带通 + 工频陷波，尽量保留 ST | 陷波 50/60/关 |
| 监护 0.67–40 Hz | 监护级带通 + 陷波，抑基线漂移 | 陷波 50/60/关 |
| 默认清洗 0.5–40+50 Hz | 对齐 Kit `clean_ecg(default)` | 陷波固定 50 Hz |
| 仅去基线 | 高通去漂移 | cutoff（默认 0.5 Hz） |
| 自定义 | 自定义带通 ± 可选陷波 | 低/高/阶、是否陷波 |

**注意**

- 低采样率时「诊断」的 150 Hz 会自动下调到 Nyquist 以下。  
- 短记录可能导致滤波失败 → 提示错误并旁路该通道。  
- 与 NK 预设互斥：选 NK 后不再叠加 Kit。

---

## 4 NeuroKit2：ECG（`ecg_clean`）

官方用途：去噪、提高后续峰值检测等分析的稳定性。本软件下拉前缀为 `NK …`。

### 4.1 方法一览

| 本软件显示 | method | 算法功能（据 NeuroKit2 文档） | 视觉/用途提示 |
|------------|--------|------------------------------|---------------|
| NK neurokit | `neurokit` | 默认：0.5 Hz 高通 Butterworth（阶数 5）+ 工频滤波（默认 50 Hz） | 通用清洗，变化通常明显 |
| NK biosppy | `biosppy` | BioSPPy：FIR 约 **0.67–45 Hz**（阶与采样率相关）；0.67 Hz 对应约 40 bpm 下限 | 监护式频带 |
| NK Pan-Tompkins | `pantompkins1985` | Pan & Tompkins (1985)：带通 **5–15 Hz** | 为 QRS 检测优化，**会明显改变形态**，不宜作诊断阅图唯一依据 |
| NK Hamilton | `hamilton2002` | Hamilton (2002)：带通 **8–16 Hz** | 同上，偏 QRS |
| NK Elgendi | `elgendi2010` | Elgendi et al. (2010)：带通 **8–20 Hz** | 同上 |
| NK EngZeeMod | `engzeemod2012` | Engelse & Zeelenberg 相关管线 | 文献复现用 |
| NK VG | `vg` | Visibility Graph 相关：**4.0 Hz 高通**（阶数 2） | 去低频为主 |
| NK TemplateConv | `templateconvolution` | 模板卷积相关清洗（见 NK 示例） | 文献/实验用 |

### 4.2 ECG 参数

当前版本通过 NK 调用时，主要固定为：

- `sampling_rate` = 通道真实采样率  
- `method` = 下拉所选  

工频等更细 kwargs 若需暴露，以后续版本「参数…」为准；Kit 分区的陷波对话框**不**改变已选 NK ECG method 的内部公式（两组后端独立）。

### 4.3 ECG 使用注意

1. **阅图 vs 检波**  
   Pan-Tompkins / Hamilton / Elgendi 等窄带通会强烈改变 QRS 外观，适合算法对比或检波前处理，**不适合**替代诊断级形态观察。诊断形态请优先 Kit「诊断」或谨慎使用 `neurokit`/`biosppy`。

2. **一次只选一种**  
   不要假设「先 Kit 再 NK」；本软件不会静默串联。

3. **长记录**  
   切换预设会对**可见** ECG 通道整段预计算，并显示等待对话框；Holter 可能需数秒至更久。

4. **失败**  
   计算失败会提示「预处理失败」，该通道回退显示原始。

---

## 5 NeuroKit2：呼吸 RESP（`rsp_clean`）

适用于通道名识别为呼吸的信号（如 `RESP`）。

### 5.1 方法一览

| 本软件显示 | method | 算法功能 | 是否常有明显波形变化 |
|------------|--------|----------|----------------------|
| NK Khodadad2018 | `khodadad2018` | 二阶 Butterworth **带通 0.05–3 Hz**（实现与原文略有差异，见 NK issue #950） | **通常有**（去高频、限呼吸频带） |
| NK biosppy | `biosppy` | 二阶带通 **0.1–0.35 Hz** + 恒定去趋势 | **通常有**（更窄，偏呼吸率） |
| NK Hampel | `hampel` | **Hampel 中值滤波**：滚动中位数 + MAD；偏离超过 `threshold × MAD` 的点替换为中位数。默认窗长约 **0.1 s** | **经常几乎无变化**（干净信号无尖刺时属正常） |

> NeuroKit2 另有 `charlton2021`（约 1 Hz 低通）等，本软件当前未全部露出。

### 5.2 RESP 参数

| 参数 | 本软件位置 | 默认 | 含义 |
|------|------------|------|------|
| **Hampel threshold**（状态栏 `thr=`） | 参数… → Hampel threshold | **3** | 离群判定倍数：偏差 \(> threshold \times MAD\) 则替换。与 NK / Matlab Hampel 常用默认一致 |

| threshold | 效果 |
|-----------|------|
| 更小（如 2） | 更敏感，可能误改正常起伏 |
| **3** | 常规去尖峰（推荐默认） |
| 更大（如 5） | 更保守，只打很离谱的点 |

**仅在 method=`hampel` 时生效**；Khodadad / biosppy 不使用该参数。

### 5.3 RESP 使用注意

1. **Hampel「没变化」≠ 没运行**  
   它不是带通，只去尖刺。BIDMC 等较干净呼吸带信号上肉眼可几乎不变。要明显去噪请用 **Khodadad2018** 或 **biosppy**。

2. **biosppy 频带很窄（0.1–0.35 Hz）**  
   可能过度平滑呼吸波形，按分析目标选用。

3. **必须先在 RESP 下拉开启**  
   只开 ECG 预处理时，RESP 仍为原始。

---

## 6 NeuroKit2：PPG / PLETH（`ppg_clean`）

适用于 `PLETH`、`PPG` 等脉搏波通道。用于降噪、改善后续收缩峰检测等。

### 6.1 方法一览

| 本软件显示 | method | 算法功能 | 是否常有明显波形变化 |
|------------|--------|----------|----------------------|
| NK Elgendi | `elgendi` | Butterworth **带通 0.5–8 Hz**（NK 默认 PPG 清洗） | **通常有**（推荐日常） |
| NK Nabian2018 | `nabian2018` | **低通 40 Hz**（阶数 2）。`heart_rate` **不改截止频率**，只做适用范围检查 | **经常几乎无变化**（监护 PLETH 本就偏低频时属正常） |
| NK Langevin2021 | `langevin2021` | 二阶带通 **0.7–3.5 Hz**（某可穿戴验证管线；NK 说明参数非系统优化） | **通常有**（更窄，可能削高频成分） |

> NK 另有 `goda2024`（0.5–12 Hz Chebyshev II）等，本软件当前未露出。

### 6.2 PPG 参数

| 参数 | 本软件位置 | 默认 | 含义 |
|------|------------|------|------|
| **Nabian HR**（状态栏 `HR=`） | 参数… → Nabian HR | **75** | 仅 `nabian2018`：假设心率（bpm），用于检查 \(40 \ge 10\times(HR/60)\) 且 \(40 < fs/2\)。来源为 NK 文档示例常用值，作通用占位 |

**Nabian 检查公式（官方）**

- 低通截止固定 **40 Hz**  
- 若提供 `heart_rate`：须满足  
  \(40 \ge 10 \times (HR/60)\) 且 \(40 < 0.5 \times fs\)  
- 不满足则 NK 抛错 → 本软件提示预处理失败  

| HR 填写 | 说明 |
|---------|------|
| **75（默认）** | 与 NK 示例一致，静息左右的通用占位，用法正确 |
| 记录真实平均心率 | 更严谨；**仍不改变** 40 Hz 低通形态，只影响检查是否通过 |
| 极高 HR + 低采样率 | 可能直接失败（预期行为） |

**仅在 method=`nabian2018` 时使用 HR**；Elgendi / Langevin 忽略该参数。

### 6.3 PPG 使用注意

1. **Nabian「没变化」常见且正常**  
   125 Hz 采样的监护 PLETH 能量多已在 40 Hz 以下。要明显清洗请用 **Elgendi** 或 **Langevin2021**。

2. **Langevin 上限 3.5 Hz 较窄**  
   NK 提示主要用于研究复现，可能削弱部分高频成分。

3. **与 ECG 独立**  
   开 ECG「监护」不会自动清洗 PLETH；需在 PPG 下拉单独选择。

---

## 7 「参数…」对话框对照

| 对话框项 | 作用于 | 说明 |
|----------|--------|------|
| 诊断/监护 陷波 50/60/关 | Kit 诊断、监护 | 「默认清洗」固定 50 Hz，不受此项影响 |
| 仅去基线 cutoff | Kit 仅去基线 | 默认 0.5 Hz |
| 自定义低/高/阶 + 是否陷波 | Kit 自定义 | 完全由对话框决定 |
| Hampel threshold | RESP → NK Hampel | 默认 3 |
| Nabian HR | PPG → NK Nabian2018 | 默认 75 |

修改后点「应用」会清空相关缓存并重新计算（有等待框）。

---

## 8 操作流程建议

1. 打开记录 → 确认通道勾选（隐藏通道可不预计算）。  
2. 选 **预处理**；ECG 选 Kit 或 NK 之一。  
3. 若有 RESP/PLETH，在对应下拉单独选择方法。  
4. 需要时打开 **参数…** 调整陷波 / Hampel / Nabian HR。  
5. 对比：切回 **原始** 查看差异；导出时选择「原始」或「当前清洗视图」。  
6. 等待对话框出现表示正在后台计算；结束后自动关闭并刷新图。

---

## 9 常见问题

**Q: 选了预处理，RESP/PLETH 没变？**  
A: ECG 预设不会处理它们。请在 RESP/PPG 下拉单独开启。

**Q: NK Hampel / Nabian 几乎看不出差别？**  
A: 多数情况下正常（见 §5.3、§6.3）。换 Khodadad / Elgendi 验证「能看出变化」的路径。

**Q: 提示未安装 neurokit2？**  
A: `pip install -r requirements-optional.txt` 后重启软件。

**Q: 预处理失败？**  
A: 查看提示原文。常见原因：采样率过低导致截止非法、Nabian 的 HR/fs 检查失败、信号过短、依赖缺失。失败通道回退 raw。

**Q: 导出里写什么？**  
A: 元数据含 `backend`（`ecgdatakit` / `neurokit2`）、`method`/`op`、以及 Hampel `threshold`、Nabian `heart_rate` 等，便于复现。

---

## 10 官方文档与参考

- NeuroKit2：[`ecg_clean`](https://neuropsychology.github.io/NeuroKit/functions/ecg.html)、[`rsp_clean`](https://neuropsychology.github.io/NeuroKit/functions/rsp.html)、[`ppg_clean`](https://neuropsychology.github.io/NeuroKit/functions/ppg.html)  
- 本仓库设计：[`ecg_clean.md`](ecg_clean.md)  
- API 备忘：[`neurokit2_helper.md`](neurokit2_helper.md)  
- 可选依赖：[`requirements-optional.txt`](requirements-optional.txt)

文献线索（完整列表以 NeuroKit2 文档 References 为准）：Pan & Tompkins (1985)、Hamilton (2002)、Elgendi et al. (2010)、Khodadad et al. (2018)、Nabian et al. (2018)、Langevin et al. (2021) 等。

---

## 11 版本说明

本文描述与当前实现（Kit P1 + NeuroKit2 P2）对齐。若下拉增加新 method 或参数项，以软件界面与 `CHANGELOG.md` 为准，并同步更新本文。
