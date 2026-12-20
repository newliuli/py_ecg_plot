# WFDB / PhysioBank 标记类型

来源：PhysioBank Annotations（MIT-BIH / WFDB 标准符号），与本机 `wfdb.io.annotation.ann_labels` 一致。  
多数数据库沿用下表含义；个别库可能有扩展，以该库说明为准。

本软件：

- **BEAT**：心拍类符号（N、V、A…）
- **RHYTHM**：节律变化 `+`，图上常显示 Aux（如 `(N`、`(AFIB`）
- **EDIT（扩展标记）**：可编辑层；也可放 IBI 数值（如 `0.800`、`|0.800`、`d-0.019`），不属于 WFDB 心拍码

---

## 1. 心拍标记（Beat）

| 符号 | 简称 | 说明 |
|------|------|------|
| N | NORMAL | 正常心拍（部分查看器显示为 ·） |
| L | LBBB | 左束支传导阻滞心拍 |
| R | RBBB | 右束支传导阻滞心拍 |
| B | BBB | 束支阻滞（未分左右） |
| A | APC | 房性早搏 |
| a | ABERR | 差异性传导的房早 |
| J | NPC | 交界性（结性）早搏 |
| S | SVPB | 室上性早搏/异位 |
| V | PVC | 室性早搏 |
| r | RONT | R-on-T 室早 |
| F | FUSION | 室性融合波 |
| e | AESC | 房性逸搏 |
| j | NESC | 交界性逸搏 |
| n | SVESC | 室上性逸搏 |
| E | VESC | 室性逸搏 |
| / | PACE | 起搏心拍 |
| f | PFUS | 起搏与正常融合 |
| Q | UNKNOWN | 无法分类的心拍 |
| ? | LEARN | 学习阶段未分类 |

计算 RR / IBI 时一般只用心拍类时间点（本软件：`get_beat_items_for_rr`，不含 RHYTHM）。

---

## 2. 非心拍标记（Non-beat）

| 符号 | 简称 | 说明 |
|------|------|------|
| [ | VFON | 室扑/室颤开始 |
| ! | FLWAV | 室扑波 |
| ] | VFOFF | 室扑/室颤结束 |
| x | NAPC | 未下传 P 波（阻滞的房早） |
| ( | WFON | 波形起点 |
| ) | WFOFF | 波形终点 |
| p | PWAVE | P 波峰 |
| t | TWAVE | T 波峰 |
| u | UWAVE | U 波峰 |
| ^ | PACESP | 未夺获起搏钉 |
| \| | ARFCT | 孤立 QRS 样伪差 |
| ~ | NOISE | 信号质量变化 |
| + | RHYTHM | 节律变化（详见 Aux） |
| s | STCH | ST 段变化 |
| T | TCH | T 波变化 |
| * | SYSTOLE | 收缩期 |
| D | DIASTOLE | 舒张期 |
| = | MEASURE | 测量注释 |
| " | NOTE | 注释/说明 |
| @ | LINK | 外链（Aux 含 URL） |

说明：

- `~`、`|`：`subtyp` 低 4 位可表示对应导联噪声，高 4 位表示不可读（主观判断）。
- `+` / `s` / `T` / `=` / `"`：细节多在 **Aux** 字符串。

数值码（`label_store` / anntyp）与符号对应见 WFDB `ecgcodes.h` 或 Python：

```python
from wfdb.io.annotation import ann_labels
for lab in ann_labels:
    print(lab.label_store, lab.symbol, lab.short_description, lab.description)
```

---

## 3. 常见节律 Aux（`+` 的 aux）

约定：节律 Aux 常以 `(` 开头。本软件导出 atm 时，节律通道或 `(` 开头标签会写成 `Type=+`，Aux=原文。

| Aux | 说明 |
|-----|------|
| (N | 窦性心律 |
| (SBR | 窦缓 |
| (SVTA | 室上速 |
| (AFIB | 房颤 |
| (AFL | 房扑 |
| (AB | 房性二联律 |
| (B | 室性二联律 |
| (T | 室性三联律 |
| (VT | 室速 |
| (VFL | 室扑 |
| (IVR | 室性自主心律 |
| (BII | 二度房室阻滞 |
| (NOD | 交界性心律 |
| (P | 起搏心律 |
| (PREX | 预激（WPW） |

个别数据库还有其他字符串，以库文档为准。

---

## 4. 标记文件类（扩展名）

| 扩展名 | 说明 |
|--------|------|
| atr | 参考 ECG 标注（常人工复核） |
| blh / blm | 人工 / 机器心拍标签 |
| alh / alm | 人工 / 机器报警 |
| qrsc / qrs | 人工 / 机器 QRS 检测 |
| bph / bpm | 人工 / 机器血压搏动检测 |

---

## 5. 属性字段（单条标记）

| 字段 | 含义 |
|------|------|
| time / sample | 指向采样点或时间 |
| anntyp | 数值类型码 → 符号 |
| subtyp / chan / num | 上下文小整数（−128…127） |
| aux | 自由文本（节律、注释、URL 等） |

PhysioBank ATM 文本示例（atm）：

```text
Time,Sample#,Type,(code),Sub,Chan,Num,Aux
[00:00:00.016],8,N,1,0,0,0,
[00:00:01.200],600,+,13,0,0,0,(N
```

---

## 6. 本软件相关注意

- 打开 WFDB 时心拍进 **BEAT**，节律进 **RHYTHM**。
- **复制标记** → 拷到扩展行 EDIT；**复制 IBI** → 扩展行写秒级 IBI（如 `0.800`）。
- IBI 整理标签 `| + - o d` 是本软件预处理约定，**不是** WFDB/MIT-BIH 标准码。
- 去趋势后的 `d-0.019` 是残差（频域常用），与 `0.800` 秒级 IBI（时域常用）含义不同。

## 参考

- https://archive.physionet.org/physiobank/annotations.shtml  
- Python：`wfdb.show_ann_labels()` / `wfdb.io.annotation.ann_labels`
