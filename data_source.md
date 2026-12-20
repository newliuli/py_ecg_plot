# data_source

运行中的数据接口。各种文件读进来之后，都变成同一个 `DataSource`：按名字取波形和标记，按时间窗切片。绘图、导出、预处理都走这一层。

实现文件：`data_source.py`

当前一次只挂一份数据源。实时流、多份记录同时加载，代码里还没有。

---

## 结构

```
DataSource
    名称、类型、来源类别、文件大小
    起止时间（毫秒）、基准日期（可空）
    波形通道名[]
    标记通道名[]
    通道字典
        波形  DataWaveList     名称、分组、采样率、mV 序列、起止时间
        标记  DataAnnotationList
            DataAnnotation     符号、起点毫秒、终点毫秒、是否画到图上
```

波形内部一律存 mV。各通道自带采样率，按时间窗取数时用该通道自己的采样率换算下标。

时间点标记的起点和终点相同。节律标记用起点表示该段开始。

---

## 标记分层

| 层 | 通道 | 说明 |
|----|------|------|
| 原始 | `BEAT` | 心拍。只读 |
| 原始 | `RHYTHM` | 节律。只读 |
| 原始 | `WAVE` | 界点，如 `(p`、`)N`、`t`。只读 |
| 扩展 | `EDIT` | 波形上方编辑行。可改符号和时间，可清空 |

原始标记来源记在 `get_original_ann_source()`，扩展标记来源记在 `get_edit_ann_source()`。WFDB 写成 `目录/记录.扩展名`；从文件导入则记文件路径。

扩展行标题默认「标记」，IBI 写入后为 `IBI`。

---

## 通道分组

`infer_wave_data_group` 按通道名分成 `ecg` / `resp` / `ppg` / `spo2` / `other`。`RESP`、`PLETH`、`PPG`、心率、血压等不会被当成 ECG。预处理按这个分组选算法，见 [ecg_clean.md](ecg_clean.md)。

导联名会做大小写和别名归一。`AVR` 写成 `aVR`。

有 I、II 且缺少 III / aVR / aVL / aVF 时，`ensure_derived_limb_leads` 按标准肢体导联公式补齐，已有同名导联不覆盖。补出来的导联记在 `get_derived_wave_names()`。

---

## 读取

| 类 | 来源 | 说明 |
|----|------|------|
| `DataSourceWfdb` | 本地 WFDB，或 PhysioNet | 波形转 mV。心拍进 `BEAT`，节律进 `RHYTHM`，界点进 `WAVE`。可指定标注扩展名 |
| `DataSourceAhaTxt` | AHA TXT | 两通道，默认 250 Hz。行内注释进 `BEAT` |
| `DataSourceCsv` | 宽表 `.csv` / `.txt` | 可有时间列、表头、单位行、末列 `ann`。`uV` 会换成 mV。采样率来自注释、参数，或由时间列推算 |
| `DataSourceEcgFileTxt12bit` | 12 bit 整数 TXT | 8 通道展开成 12 导联，或单通道 `ECG`。演示入口仍保留；打开 TXT 对话框走宽表或 AHA |
| `DataSourceEcgDataKit` | HL7 aECG、Sierra、MUSE、EDF、DICOM、ISHNE、SCP 等 | 只装波形。格式细节见 [ecgdatakit_helper.md](ecgdatakit_helper.md) |

`load_txt_file` 按种类打开 AHA 或宽表。`analyze_txt_file` 只看文件头尾，给出通道名、是否有标记、能否确定采样率。

WFDB 读取见 [wfdb_helper.md](wfdb_helper.md)。

---

## 按时间取数

- `get_wave(name, start_ms, end_ms)`：该通道在时间窗内的 mV 序列
- `get_annotation(name, start_ms, end_ms)`：窗内标记
- `get_data_start_time_ms` / `get_data_end_time_ms`：整段记录范围
- `get_base_datetime`：有基准日期时，时间轴显示年月日

---

## 标记与 IBI

导入前须已有波形。

- `import_annotations_from_file`：标记 txt/csv。写入原始层时替换 `BEAT` / `RHYTHM`，保留 `EDIT`；写入扩展层时只改 `EDIT`
- `import_wfdb_annotations`：按记录导入 `atr`、`q1c`、`pu` 等。可一次多种，标签前加扩展名
- `copy_original_to_edit`：把原始 `BEAT` / `RHYTHM` / `WAVE` 复制到 `EDIT`
- `update_edit_annotation`：改扩展标记的符号或时间，并按时间重排
- `clear_edit_annotations`：清空扩展标记
- `compute_rr_from_annotations`：优先用 `BEAT`，否则用 `EDIT`，算出 RR
- `copy_ibi_from_annotations` / `import_ibi_as_edit` / `apply_ibi_series_to_edit`：把 IBI 写成扩展行，标签为秒、三位小数
- `apply_ibi_clean_to_edit`：把整理后的 IBI 写回扩展行

标记文件两种格式：`atm`（与 PhysioBank `100.atr.txt` 相同的列）和 `simple`（`Time,Ann`）。时间列可以是秒、毫秒或 `hh:mm:ss.sss`。

---

## 导出

`export_waveforms_to_csv` 写宽表。可选通道、时间格式、`mV` / `uV`、末列 `ann`、另写标记文件、重采样后的数据和预处理注释。导出数值可换成当前清洗视图。

`export_annotations_to_csv` 按原始层或扩展层导出标记。

`export_ibi_to_csv` 只导出扩展标记里已有的 IBI，不重新从心拍计算。

---

## 尚未做

| 项 | 状态 |
|----|------|
| 实时数据流 | 未做。当前是整段读入后按时间窗切片 |
| 多份数据源同时加载 | 未做。绘图组件一次绑定一份 `DataSource` |
| 同类型记录对比 | 未做 |
