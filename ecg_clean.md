# 心电 / 多参数清洗与滤波（显示与导出）

> **使用者说明（算法、参数、注意）**：见 [`user_guide_clean.md`](user_guide_clean.md)。

对照当前实现：`DataSource` 保存打开时的**原始物理量波形**；`EcgPlot` / 单导联通过 `get_wave(name, t0, t1)` 取窗显示；导出走 `export_waveforms_to_csv`，默认写的就是同一套原始通道。

本文整理：**滤波 / 去基线如何切换、显示与导出如何一致且可追溯。**  
实现前以本文为准；不先改代码。

---

## 0 路线图（已定）

| 阶段 | 后端 | 目标 | 依赖 |
|------|------|------|------|
| **P1 基本预处理（当前第一步）** | **ECGDataKit** `processing.filters`（及 `clean_ecg(..., method="default")`） | 诊断/监护带通、去基线、陷波、可调 Butterworth 链；显示与导出打通 | 已有 `ecgdatakit[holter,dicom]` + **scipy**（Kit 滤波需要；缺则提示 `pip install scipy` 或 `ecgdatakit[processing]`） |
| **P2 文献级清洗（下一步）** | **NeuroKit2**（可选依赖，见 §12） | 按组 `ecg_clean` / `rsp_clean` / `ppg_clean` 多 method | `requirements-optional.txt`，不进核心安装 |
| P3+ | Kit `clean` 其它 method / DeepFADE 等 | 按需；不阻塞 P1 | biosppy / torch 等，一律可选 |

**原则**：P1 不依赖 neurokit2；装核心依赖即可做基本预处理。P2 在同一套 `CleanSession` 上**追加**后端与预设，不推翻 P1 交互与缓存模型。

算法能力对照：

| 来源 | API / 能力 | 阶段 |
|------|------------|------|
| Kit `filters` | `lowpass` / `highpass` / `bandpass` / `notch` / `remove_baseline` / `diagnostic_filter` / `monitoring_filter` | **P1** |
| Kit `clean` | `clean_ecg(..., method="default")` → 0.5–40 Hz + 50 Hz 陷波 | **P1**（与自定义链等价的一键预设） |
| Kit `clean` | `biosppy` / `neurokit2` / `combined` / `deepfade` | 暂不接；P2 优先直连 `neurokit2` helper（method 更全） |
| NeuroKit2 | `ecg_clean` / `rsp_clean` / `ppg_clean` 多 method | **P2** |

Kit 滤波实现要点（已存在，本仓库封装调用即可）：

- Butterworth + SOS + **零相位** `sosfiltfilt`（保形态、无相移）
- `diagnostic_filter`：0.05–150 Hz + 陷波（诊断级）
- `monitoring_filter`：0.67–40 Hz + 陷波（监护级）
- `remove_baseline`：高通默认 0.5 Hz
- `notch`：默认 50 Hz，可调 60 Hz / Q
- 输入可为 numpy；须传真实 `fs`

本仓库封装建议：`ecgdatakit_helper` 增加薄封装（或独立 `ecg_filter_kit.py`），**对内吃 ndarray+fs，对外不强迫业务层构造 Kit `Lead`**。

---

## 1 目标与原则

| 原则 | 说明 |
|------|------|
| 原始可恢复 | 打开文件得到的通道数据视为 **raw**；滤波只产生视图/缓存层，默认不覆盖 raw |
| 显示与导出同源 | 「正在看」的处理结果可导出；另保留「始终导出原始」 |
| 参数可复现 | 记录 `backend`（`ecgdatakit` / `neurokit2` / …）、`preset`/`method`、频带、陷波、阶数、`fs`；写入状态栏与导出元数据 |
| 算法可插拔 | UI 选预设；实现藏在 Session + helper，不散落在 `ecg_plot` |
| 性能可控 | Holter 优先懒计算可见通道 / 按窗+重叠，见 §5 |
| **按信号类型作用域** | P1 滤波面向 **ECG**；RESP/PPG/`other` **旁路**。P2 再按组接 NK |
| **NK 可选** | neurokit2 **不进**核心 `requirements.txt`（§12）；P1 不需要它 |
| **Kit 复用** | 基本预处理优先调 Kit 已实现 API，避免自造一套重复 Butterworth |

**非目标**

- 改写磁盘上的 WFDB / TXT 源文件  
- 滤波后自动重检 QRS 并覆盖 `BEAT`（分析另议）  
- 实时流式监护滤波  
- P1 对 RESP/PPG 套用 ECG 诊断/监护带通  
- P1 接入 DeepFADE / biosppy（可选后续）  

---

## 2 需求条目

### 2.1 切换（P1 + 预留 P2）

| 编号 | 需求 | 阶段 | 说明 |
|------|------|------|------|
| C1 | 一键关滤波 | P1 | 「原始」= 与今天一致 |
| C2 | 选 ECG 预处理预设 | P1 | 下拉：关闭 / 诊断 / 监护 / 默认清洗 / 仅去基线 / 自定义… |
| C3 | 改基本参数 | P1 | 陷波 50/60 Hz；自定义：low/high/order；去基线 cutoff。「应用」后生效 |
| C4 | 状态可见 | P1 | 例：`ECG:监护(0.67–40+50Hz)` 或 `原始` |
| C5 | 按通道作用域 | P1 | 默认同组（ECG）全部通道同一预设；非 ECG 旁路 |
| C6 | 按组多后端 | P2 | ECG/RESP/PLETH 各自 NK method；与 P1 预设并列或分栏 |
| C7 | NK 多算法 | P2 | 见 `neurokit2_helper.md` |

### 2.2 显示

| 编号 | 需求 | 阶段 | 说明 |
|------|------|------|------|
| D1 | 图上画当前视图 | P1 | 取波走 `CleanSession` |
| D2 | 切换不丢位置 | P1 | 保持偏移、增益、通道勾选 |
| D3 | 标记仍挂在时间上 | P1 | BEAT/RHYTHM/EDIT 不因滤波平移 |
| D4 | 非 ECG 旁路 | P1 | 只开 ECG 预处理时，RESP/PLETH 仍为 raw |
| D5 | raw/clean 叠画 | 后期 | 可选 |

### 2.3 导出

| 编号 | 需求 | 阶段 | 说明 |
|------|------|------|------|
| E1 | 导出可选数据源 | P1 | **原始** / **当前清洗视图** |
| E2 | 元数据 | P1 | `backend=ecgdatakit`、`preset`、频带、陷波、`fs`、`clean_channels` |
| E3 | 标记导出独立 | P1 | 仍按原始/扩展层 |
| E4 | 再打开 | P1 | 导出清洗波当新 raw；不自动套用 |
| E5 | 混通道 | P1 | 仅 ECG 已启用清洗的列写 clean，其余 raw |

### 2.4 为何 P1 只用 ECG 滤波

Kit `filters` / `clean_ecg` 均为 **ECG** 设计（诊断/监护频带、工频陷波）。  
RESP/PPG 频带不同，**禁止**套用 `diagnostic_filter` / `monitoring_filter`。  
多参数组清洗留到 **P2 NeuroKit2** 的 `rsp_clean` / `ppg_clean`。

---

## 3 推荐交互

### 3.1 P1（基本预处理）

```text
[波形: 原始 | 预处理]

ECG 预处理  [监护 ▼]  [参数…]
```

预设示例（显示名 → 内部）：

| 显示 | preset id | 调用（概念） |
|------|-----------|--------------|
| 关闭 | `ecg_off` | 旁路 |
| 诊断 | `ecg_kit_diagnostic` | `diagnostic_filter(..., notch_freq=)` |
| 监护 | `ecg_kit_monitoring` | `monitoring_filter(..., notch_freq=)` |
| 默认清洗 | `ecg_kit_default` | `clean_ecg(..., method="default")` 或等价 bandpass(0.5,40)+notch(50) |
| 仅去基线 | `ecg_kit_baseline` | `remove_baseline(..., cutoff=)` |
| 自定义… | `ecg_kit_custom` | `bandpass` ± 可选 `notch`；参数对话框 |

- **波形=原始**：忽略预设，全 raw。  
- **波形=预处理**：ECG 用当前预设；非 ECG 旁路。  
- 参数对话框：陷波频率（50/60/关）、自定义 low/high/order、基线 cutoff。  
- `Ctrl+0`：回原始。

P1 **不必**露出 RESP/PLETH 下拉。

### 3.2 P2（NeuroKit2 追加）

在 ECG 下拉增加分区，或「高级清洗」：

```text
ECG 预处理
  —— 基本（Kit）——
  诊断 / 监护 / …
  —— 文献（NeuroKit2，需可选依赖）——
  NeuroKit / BioSPPy / Pan-Tompkins / …   ← 未装则灰显 + 安装提示
RESP / PLETH  [关闭 ▼]   ← 仅 P2
```

同一组同时只激活**一个**预设（Kit 或 NK），不静默串联两套。

### 3.3 菜单与反馈

| 位置 | 项 |
|------|----|
| 工具栏 / 菜单「处理」 | 原始↔预处理、ECG 预设、参数 |
| 导出 | 原始 / 当前视图 + 只读摘要 |
| 缺 scipy | Toast：滤波不可用，提示安装；主程序其余功能正常 |
| 计算中 | 禁用下拉；失败 Toast，退回「关闭」 |

---

## 4 算法与预设

### 4.1 统一接口（逻辑）

```text
CleanBackend = "ecgdatakit" | "neurokit2" | "off"

CleanPreset:
  id: str
  label: str
  applies_to: ["ecg"] | ["resp"] | ["ppg"]
  backend: CleanBackend
  # ecgdatakit:
  kit_op: "diagnostic_filter" | "monitoring_filter" | "remove_baseline"
           | "default_clean" | "bandpass" | "notch" | "highpass" | "lowpass"
  kit_params: dict          # notch_freq, low, high, order, cutoff, quality, ...
  # neurokit2 (P2):
  nk_function: "ecg_clean" | "rsp_clean" | "ppg_clean"
  nk_method: str
  nk_extra: dict

CleanSession:
  overview: "raw" | "clean"
  group_preset: { "ecg": preset_id|None, "resp": None, "ppg": None }
  cache: key = (group, channel, preset_id, params_hash, fs)
```

约束：

- `applies_to` 与通道 `data_group` 不一致 → 拒绝，旁路  
- 输入输出同长度；单位不变；不原地改 DataSource raw  
- Nyquist：cutoff 须 &lt; fs/2；Kit 会抛错，Session 捕获后 Toast 并旁路  
- 短记录：`sosfiltfilt` 对极短信号可能失败 → 旁路或降阶，需有明确提示  

### 4.2 P1 ECG 预设（ECGDataKit）

| 预设 id | 显示名 | kit_op | 默认参数 | 备注 |
|---------|--------|--------|----------|------|
| `ecg_off` | 关闭 | — | | |
| `ecg_kit_diagnostic` | 诊断 | `diagnostic_filter` | notch_freq=50 | 0.05–150 Hz + 陷波；保 ST 形态 |
| `ecg_kit_monitoring` | 监护 | `monitoring_filter` | notch_freq=50 | 0.67–40 Hz + 陷波；抑基线漂移 |
| `ecg_kit_default` | 默认清洗 | `default_clean` | 0.5–40 + notch 50 | 对齐 Kit `clean_ecg(method="default")` |
| `ecg_kit_baseline` | 仅去基线 | `remove_baseline` | cutoff=0.5, order=2 | |
| `ecg_kit_custom` | 自定义 | `bandpass` ± `notch` | 用户填写 | 参数对话框 |

调用形态（封装层）：

```text
# 数组路径（推荐）
from ecgdatakit.processing import filters as kf
kf.monitoring_filter(x, notch_freq=50, fs=int(fs))   # x: ndarray
# 返回 Lead → 取 .samples 写回 cache
```

`fs` 必须用通道真实采样率。

**默认建议（P1）**：`ecg_kit_monitoring`（回顾浏览更稳）；诊断解读场景用户可改「诊断」。

### 4.3 P2 NeuroKit2 预设（下一步，不阻塞 P1）

详见 [`neurokit2_helper.md`](neurokit2_helper.md)。摘要：

| 组 | API | method 示例 |
|----|-----|-------------|
| ECG | `ecg_clean` | neurokit, biosppy, pantompkins1985, … |
| RESP | `rsp_clean` | khodadad2018, biosppy, hampel |
| PPG | `ppg_clean` | elgendi, nabian2018, langevin2021 |

P2 实现时：`neurokit2_helper` 懒加载 + `is_neurokit2_available()`；未装则仅 Kit 预设可用。

### 4.4 作用域旁路

```text
CleanSession.get_wave(data, name, t0, t1):
  if overview == raw: return raw
  group = channel.data_group
  preset = group_preset.get(group)
  if preset is None or preset is off: return raw
  if group not in preset.applies_to: return raw
  return cache_or_compute(...)
```

### 4.5 封装职责

| 模块 | 职责 |
|------|------|
| `ecgdatakit` 滤波封装（helper 扩展或 `ecg_filter_kit.py`） | 调 `filters.*` / `clean_ecg(default)`；ndarray↔Lead；捕获 scipy 缺失 |
| `neurokit2_helper.py` | **P2**：懒加载 NK；`clean_ecg/rsp/ppg`；可用性探测 |
| `ecg_clean.py` | Preset 表、`CleanSession`、cache、按组路由 |
| `dialog_clean.py` | P1 参数（陷波/频带）；P2 再加 NK 参数 |
| `ecg_plot.py` 等 | 总览 + ECG 预设下拉 |

---

## 5 数据流与缓存

### 5.1 分层

```text
DataSource (raw)
    │
    ▼
CleanSession
    ├─ overview raw → 全旁路
    └─ overview clean
         ├─ ecg  → Kit filters / (P2) NK   → cache
         ├─ resp → off | (P2) rsp_clean
         └─ ppg  → off | (P2) ppg_clean
    │
    ├─► 显示
    └─► 导出
```

### 5.2 取波

绘图与导出统一走 `CleanSession.get_wave`。Session 挂在 Page/Demo；`set_data` 时 `reset()`。

### 5.3 缓存

- key：`(group, channel, backend, preset_id, params_hash, fs)`  
- 仅 ECG（及日后启用组）建 cache  
- 长记录：懒计算**可见** ECG 通道；切换预设只清 ECG cache  

### 5.4 与通道勾选

隐藏通道可不预计算；显示时再滤。

---

## 6 显示

1. 改预设/参数 → 清 ECG cache → `refresh_waves(force=True)`  
2. 状态栏：`预处理 | ECG:监护 notch=50` 或 `原始`  
3. 验收：开预处理后 ECG 变化；同屏 RESP/PLETH 与「原始」一致  

---

## 7 导出

```text
波形内容
  ○ 原始
  ● 当前清洗视图
      ECG: monitoring_filter 0.67–40 Hz, notch=50 @ 500 Hz  (ecgdatakit)
      RESP: 原始
      PLETH: 原始
```

元数据示例（P1）：

```text
# clean_overview: clean
# clean_ecg: {"backend":"ecgdatakit","op":"monitoring_filter","notch_freq":50,"fs":500}
# clean_resp: {"enabled":false}
# clean_ppg: {"enabled":false}
# clean_channels_ecg: ["I","II","V1"]
# clean_lib: ecgdatakit.processing.filters
```

---

## 8 模块与依赖

| 依赖 | 角色 |
|------|------|
| `ecgdatakit[...]` | **已在核心**；P1 调其 `processing.filters` / `clean` |
| `scipy` | Kit 滤波必需；若环境缺，P1 入口禁用并提示安装 |
| `neurokit2` | **仅 P2**；见 `requirements-optional.txt` 与 §12 |

---

## 9 分阶段落地

| 阶段 | 内容 | 验收 |
|------|------|------|
| **S0** | Kit 滤波薄封装：`filter_diagnostic/monitoring/baseline/custom`；缺 scipy 明确失败 | 单通道正弦/真实 ECG 数组可跑通 |
| **S1** | `CleanSession` + 总览原始/预处理 + ECG 预设（诊断/监护/默认/去基线）+ cache + 刷新 | 切换预设波形变；非 ECG 不变；回原始一致 |
| **S2** | 参数对话框（陷波 50/60、自定义频带） | 改参后重算正确 |
| **S3** | 导出原始/当前视图 + 元数据 | 列级 raw/clean 正确 |
| **S4** | Holter：可见通道懒计算 / 必要时按窗 | 不卡死 |
| **S5（P2）** | `neurokit2_helper` 懒加载；ECG NK 预设接入同一 Session | ✅ 无 NK 时 Kit 仍可用；有 NK 时 method 可选 |
| **S6（P2）** | RESP / PPG NK 清洗 | ✅ 分组隔离 |
| **S7** | raw/clean 叠画、配置记忆 | 可选 |

---

## 10 决策摘要

1. **第一步（P1）**：用 **ECGDataKit `filters`**（及 `clean` 的 default）做基本波形预处理；不依赖 neurokit2。  
2. **下一步（P2）**：可选对接 NeuroKit2 分组清洗；结构预留 per-group。  
3. **交互**：总览原始/预处理 + ECG 预设下拉；默认建议「监护」。  
4. **隔离**：P1 仅 ECG；非 ECG 旁路。  
5. **显示/导出**：Session 统一取波；导出写清 backend/op/参数。  
6. **标记**：时间轴跟 raw。  
7. **可选依赖**：NK 仍按 §12；P1 只关心 scipy 是否可用。  

---

## 11 待产品确认

| 问题 | 默认建议 |
|------|----------|
| P1 默认预设？ | **监护** `monitoring_filter` |
| 默认陷波？ | **50 Hz**（可一键改 60） |
| 「默认清洗」是否单独露出？ | 露出（0.5–40+50），与监护区分 |
| 导出默认？ | 当前清洗视图，摘要写明 preset |
| 缺 scipy？ | 预处理入口禁用 + 安装提示；软件可继续浏览原始 |
| P2 何时做？ | S1–S4 稳定后再开 S5 |

确认后按 §9 从 **S0/S1** 开工。

**实现状态（P1）**：S0–S3 已落地（`ecg_filter_kit.py` / `ecg_clean.py` / 工具栏与导出）；S4 Holter 按窗优化可后续加强（当前为可见通道整段懒缓存）。

**实现状态（P2）**：S5–S6 已落地——`neurokit2_helper.py` 懒加载；ECG 下拉追加 NK method；RESP/PPG 独立下拉；参数对话框含 Hampel threshold / Nabian HR；导出元数据写 `backend=neurokit2` + method。未装 NK 时 Kit 仍可用，NK 项选择会提示安装。
---

## 12 NeuroKit2 作为可选功能（P2，不进核心依赖）

> P1 实现**不读**本节业务逻辑；仅保证架构不挡住日后追加。

### 12.1 目标

| 场景 | 期望 |
|------|------|
| 只要基本预处理 | 核心依赖 + scipy 即可，**不必**装 neurokit2 |
| 要文献级 / RESP/PPG 清洗 | `pip install -r requirements-optional.txt` |
| 未装 NK | 主程序与 **Kit 预处理**正常；NK 项灰显 |

### 12.2 依赖文件

```text
requirements.txt            # 核心（含 ecgdatakit），无 neurokit2
requirements-optional.txt   # neurokit2
```

### 12.3 helper 约定

- 禁止在 `ecg_plot` / `data_source` 顶层 `import neurokit2`  
- 仅 `neurokit2_helper` 内懒加载 + `is_neurokit2_available()`  
- Session 构建 P2 预设列表前探测可用性  

### 12.4 验收（P2 专项）

1. 只装核心 → Kit 预处理可用，NK 不可用且不崩。  
2. 再装 neurokit2 → ECG NK 预设可选。  
3. 启动路径不强制 import neurokit2。  

---

## 13 ECGDataKit 滤波能力清单（实现对照）

来源：`ecgdatakit.processing.filters` / `clean`（本机已安装版本）。

### 13.1 `filters`

| 函数 | 作用 | P1 预设 |
|------|------|---------|
| `lowpass(lead, cutoff, order=4, *, fs=)` | Butterworth 低通 | 自定义组件 |
| `highpass(lead, cutoff, order=4, *, fs=)` | 高通 | 自定义 / 去基线内部 |
| `bandpass(lead, low, high, order=4, *, fs=)` | 带通 | 自定义 |
| `notch(lead, freq=50, quality=30, *, fs=)` | 工频陷波 | 诊断/监护/默认/自定义 |
| `remove_baseline(lead, cutoff=0.5, order=2, *, fs=)` | 去基线（高通） | 仅去基线 |
| `diagnostic_filter(lead, notch_freq=50, *, fs=)` | 0.05–150 + 陷波 | 诊断 |
| `monitoring_filter(lead, notch_freq=50, *, fs=)` | 0.67–40 + 陷波 | 监护 |

共性：SOS + `sosfiltfilt`；可传入 ndarray + `fs`。

### 13.2 `clean.clean_ecg`

| method | 依赖 | 本路线 |
|--------|------|--------|
| `default` | scipy（经 filters） | **P1** 作「默认清洗」 |
| `biosppy` | biosppy | 暂缓 |
| `neurokit2` | neurokit2 | **P2** 改走本仓库 NK helper（method 更细） |
| `combined` | biosppy+nk | 暂缓 |
| `deepfade` | torch | 暂缓 |

### 13.3 与本仓库解析路径的关系

- Kit **解析**（打开 XML/EDF/…）与 Kit **滤波**独立：WFDB/AHA/自有 TXT 同样可对 ndarray 调 `filters.*(x, fs=…)`。  
- 打开时已有的「减中位数去直流」属于读入校正，**不算**本功能的「预处理」；用户关预处理后仍保留打开时的物理量 raw。  
