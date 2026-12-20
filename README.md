# EcgPlotDemo

单栏多通道心电回顾。用 Dear PyGui 按毫米纸显示波形、标记和预处理结果，可单独运行。

作者 Liu Chang。主页 [github.com/newliuli/py_ecg_plot](https://github.com/newliuli/py_ecg_plot)。

## 运行

需要 Python 3。先装核心依赖，再启动：

```text
pip install -r requirements.txt
python ecg_plot.py
```

入口是 `ecg_plot.py`，界面在 `ecg_plot_demo.py`。语言默认简体中文（`string_cn.xml`）。系统设置里可改成 English，重启后生效。

文献级清洗和 IBI 整理是可选功能。不装也能打开、浏览和导出原始波形：

```text
pip install -r requirements-optional.txt
```

| 包 | 装上之后 | 许可 |
|----|----------|------|
| NeuroKit2 | ECG / RESP / PPG 文献级清洗预设 | MIT |
| hrvas | 「处理 → IBI 整理」 | 上游 README 声明 GPLv3 |

Kit 诊断、监护等基本滤波随核心依赖里的 ecgdatakit 和 SciPy 提供，不依赖上面两项。本仓库不包含、也不分发 HRVAS 源码；安装后才启用 IBI 整理。

## 功能

- **打开**：WFDB（本地或在线库）、TXT（12 bit / µV）、AHA TXT，以及其他格式（HL7 aECG、Sierra、MUSE、EDF、DICOM、ISHNE、SCP）。
- **浏览**：增益、走速、导联间隔、网格、时间窗平移与播放；通道勾选与通道选择对话框。
- **标记**：原始标记与扩展标记列表，导入 TXT / WFDB 标记和 IBI，复制、导出。
- **预处理**：工具栏或「预处理参数」里切换原始 / 预处理，并分别选择 ECG、RESP、PPG 预设。清洗只改显示和导出缓存，不改磁盘上的原文件。用法见帮助菜单打开的 [user_guide_clean.md](user_guide_clean.md)。
- **文件**：属性（文件名、大小、类型、时长、通道、处理参数、标记来源）、导出数据 / 标记 / IBI。

## 代码

| 文件 | 作用 |
|------|------|
| `ecg_plot.py` | 绘图组件：单栏多通道、时间轴、标记 |
| `ecg_plot_demo.py` | 窗口、菜单、工具栏 |
| `dpg_app.py` | Dear PyGui 应用壳 |
| `ecg_ann_list_view.py` | 左栏原始 / 扩展标记列表 |
| `mouse_follow.py` | 左键拖动平移时间窗 |
| `data_source.py` | 统一数据源、导出、由 I/II 派生肢体导联 |
| `ecg_file_txt.py` / `ecg_file_aha_txt.py` | TXT / AHA TXT |
| `ecgdatakit_helper.py` | HL7、DICOM、EDF 等厂商格式 |
| `wfdb_helper.py` / `wfdb_manager.py` | WFDB 读取、在线库和本地库 |
| `dialog.py` | 打开、导出、跳转、导入 WFDB 标记、关于、属性 |
| `ecg_clean.py` / `ecg_filter_kit.py` / `neurokit2_helper.py` / `dialog_clean.py` | 预处理 |
| `hrvas_helper.py` / `dialog_ibi.py` | IBI 整理 |
| `dialog_system_config.py` / `system_config.py` | 语言、原始标记偏移、屏幕与主题 |
| `dialog_theme.py` / `theme_config.py` | 配色 |
| `screen_config_setting.py` / `screen_helper.py` / `screen_info_print.py` | 屏幕 DPI |
| `ecg_helper.py` | 颜色、毫米换算、时间格式 |
| `i18n.py` / `string_cn.xml` / `string_en.xml` | 界面字符串 |

## 文档

| 文档 | 内容 |
|------|------|
| [user_guide.md](user_guide.md) | 初次使用说明：按界面列举功能，并附操作截图 |
| [user_guide_clean.md](user_guide_clean.md) | 预处理使用说明（帮助菜单打开这一份） |
| [ecg_clean.md](ecg_clean.md) | 预处理设计 |
| [ecg_plot.md](ecg_plot.md) | 绘图组件 |
| [data_source.md](data_source.md) | 数据源 |
| [ecg_ann_list_view.md](ecg_ann_list_view.md) | 标记列表 |
| [ecgdatakit_helper.md](ecgdatakit_helper.md) | 厂商格式读取 |
| [wfdb_helper.md](wfdb_helper.md) / [wfdb_manager.md](wfdb_manager.md) | WFDB |
| [neurokit2_helper.md](neurokit2_helper.md) | NeuroKit2 封装 |
| [hrvas_helper.md](hrvas_helper.md) | HRVAS / IBI |
| [WFDB 的标记类型.md](WFDB%20的标记类型.md) | WFDB 标记符号 |

## 许可证

本仓库代码以 [MIT](LICENSE) 发布。

[user_guide.md](user_guide.md) 截图中的波形和标记来自 PhysioNet 的 MIT-BIH Arrhythmia Database 记录 `100`，按 [Open Data Commons Attribution License v1.0](https://physionet.org/content/mitdb/view-license/1.0.0/) 使用。来源与引用见该文档「截图数据来源」。

可选依赖 HRVAS 的上游 README 声明为 GPLv3。本仓库不包含、也不分发 HRVAS 源码。

