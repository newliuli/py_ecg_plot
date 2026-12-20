<!-- ecgdatakit_helper.md -->

# ECGDataKit 使用情况

库：[UMMISCO/ECGDataKit](https://github.com/UMMISCO/ECGDataKit)  
安装：`pip install "ecgdatakit[holter,dicom]"`（见 `requirements.txt`）  
本仓库封装：`ecgdatakit_helper.py` → `DataSourceEcgDataKit`（`data_source.py`）

WFDB 不走 Kit，仍用 `wfdb` / `WfdbHelper`。

## 调用链

```text
菜单「打开其他格式」
  → dialog.show_open_ecgdatakit_dialog
  → DataSourceEcgDataKit.load
  → EcgDataKitHelper.load
  → parse_ecgdatakit_record
```

选文件默认目录：`database/file_examples/`（不进 git，由 `download_file_examples.py` 拉取）。  
过滤器：`.xml` / `.edf` / `.dcm` / `.ecg` / `.hol` / `.scp`。未放 `.mwf/.mfer`（Kit 解不出）。

界面显示真实 `source_format`（如 `hl7_aecg`、`scp_ecg`），不标成 `ecgdatakit`。

## 解析路径

`parse_ecgdatakit_record`：

1. 头像 SCP（记录长度 + Section 0 ID=0）→ 自写 `_FixedSCPECGParser`，不走 Kit 默认 SCP。
2. 否则 `FileParser().parse`。
3. `ValueError` 且头是 UTF-16 且含 `restingecgdata` → 直调 `SierraXMLParser`。

Kit 类型主要用：`FileParser`、`SierraXMLParser`、`SCPECGParser`（子类覆盖）、`Lead`（SCP 解码填波形）。

## 读出后处理

- 尽量 `record.to_physical()`，导联再转 mV（`to_physical` / `convert_units("mV")`，µV 则 ×0.001）。
- 减中位数去直流，避免 Holter/EDF 中点偏置画出本行。
- 采样率：Kit `sampling_rate` → 导联 Hz → aECG XML 的 `increment` → 按时长反推 → 默认 500。常见 Hz 会吸附到 100/125/128/200/250/256/360/500/1000。
- 不解析标记。ISHNE `.ann`、SCP 注释都不进 `BEAT`/`RHYTHM`。

`EcgDataKitHelper` 对外：`load`、`get_sig_name`、`get_channel_mv`、`get_fs`、`get_source_format`、`get_file_size`、`get_base_datetime`、`get_last_error`。  
`DataSourceEcgDataKit` 只填 `DataWaveList`，并用 `source_format` / 后缀映射 `DataSourceClass`。

## 格式使用情况

对照 Kit 自称的 13 种。样本在 `database/file_examples/`。

| 格式 | 检测/后缀 | 本仓库 | 样本 | 备注 |
|------|-----------|--------|------|------|
| HL7 aECG | `<AnnotatedECG` / `.xml` | 可用 | `hl7_aecg/Example.xml` | Kit 里 Hz 常为 0，按 increment 补 500 |
| Philips Sierra XML | `<restingecgdata` / `.xml` | 可用 | `philips_sierra/` | UTF-16 走 Sierra 解析器 |
| GE MUSE XML | `<RestingECG>` / `.xml` | 可用 | `muse_xml/example.xml` | 用 musePHI `muse_ecg1.xml`（约 10 s）；合成 8 点文件看不见波 |
| SCP-ECG | Section 0 / `.scp` | 可用（自修） | `scp_ecg/Example.scp` | 见下节 |
| EDF / EDF+ | `"0       "` / `.edf` | 可用 | `edf/test_generator.edf`、`ucddb002_lifecard.edf` | 去直流；部分 Holter 通道内容相同 |
| DICOM Waveform | `DICM` @128 / `.dcm` | 可用 | `dicom/` | extra：`[holter,dicom]` |
| ISHNE Holter | `ISHNE1.0` / `.ecg` `.hol` | 波形可用 | `ishne/1-300m.ecg` | `.ann` 不走 Kit |
| MFER | `.mwf` `.mfer` | 不支持 | `mfer/ECG01.mwf` | Kit 解不出；选择器已去掉 |
| Mortara EL250 | `<ECG` + `<CHANNEL` | 未单测 | | 走 FileParser，无专用修补 |
| Mindray BeneHeart R12 | `<BeneHeartR12>` | 未单测 | | |
| GE MAC 2000 | `<MAC2000>` | 未单测 | | |
| EDAN ARC Holter | `patient.hea` + `ecgraw.dat` | 未接 | | 选择器无此组合 |
| WFDB | `.hea` + `.dat` | 不用 Kit | | `DataSourceWfdb` |

## SCP 相对 Kit / ECGToolkit

Kit 默认 SCP 会把 Section 0 CRC 当 Section ID，指针表偏移错。本仓库覆盖：

- Section 0 指针从 offset 22 起（对齐 [ECGToolkit](https://github.com/Refactoring/ECGToolkit)）
- 导联号 EN 1064：1–8 → I/II/V1–V6，61–64 → III/aVR/aVL/aVF
- 默认 Huffman（19999）按 Toolkit `InhouseDecode`
- `encoding_flag` 0/1/2：原始 / 一阶差分 / 二阶差分

已测：`Example.scp` 12 导、500 Hz、5000 点，`III = II − I`。

仍未覆盖：自定义 Huffman 表、双模态压缩、中值心拍相减。

## 未用到的 Kit 能力

- Kit 的 WFDB 解析
- MFER
- ISHNE 标注文件
- 统一模型上的诊断/患者字段（只取导联波形、采样率、`source_format`、记录日期）
- 写出/转换回厂商格式
- **`processing.filters` / `processing.clean`**：滤波与清洗（规划接入见 [`ecg_clean.md`](ecg_clean.md)；第一步用 filters 做基本预处理）
