# 处理 AHA TXT 文件（如 database/aha_txt/1001.txt）
#
# 格式：每行一次采样，逗号分隔
#   ch1,ch2,"ANN"
# - ch1/ch2：有符号整数（AHA 原始 ADC）
# - ANN：心拍注释，无注释时为 ""
#
# AHA 数据库约定（PhysioNet）：
# - 采样率 250 Hz
# - 2 通道，时长 3 小时（2_700_000 点）
# - 增益 200 ADC / mV
# - 前 2.5 小时通常无注释，最后 30 分钟有心拍标注
#
# 常见注释：N 正常，V 室早，F 融合，E 室性逸搏，P 起搏，Q 无法分类

from __future__ import annotations

import os
from typing import Optional

import numpy as np
import pandas as pd

from ecg_helper import seconds_to_hms_str, seconds_to_hmss_str

AHA_SAMPLE_RATE_HZ = 250
# AHA_GAIN_ADU_PER_MV = 200.0
AHA_GAIN_ADU_PER_MV = 1000.0
AHA_LEAD_NAMES = ["ECG1", "ECG2"]


class EcgFileAhaTxt:
    _file_path: str
    _file_size: int
    _load_ok: bool
    _sample_rate_hz: int
    _gain_adu_per_mv: float
    _lead_name: list[str]
    _seconds: float
    _ch_mv: list[np.ndarray]
    _ann_index: np.ndarray
    _ann_label: list[str]

    def __init__(self):
        self._file_path = ""
        self._file_size = 0
        self._load_ok = False
        self._sample_rate_hz = AHA_SAMPLE_RATE_HZ
        self._gain_adu_per_mv = AHA_GAIN_ADU_PER_MV
        self._lead_name = list(AHA_LEAD_NAMES)
        self._seconds = 0.0
        self._ch_mv = []
        self._ann_index = np.array([], dtype=np.int64)
        self._ann_label = []

    def load(
        self,
        file_path: str,
        *,
        sample_rate_hz: int = AHA_SAMPLE_RATE_HZ,
        gain_adu_per_mv: float = AHA_GAIN_ADU_PER_MV,
        lead_name: Optional[list[str]] = None,
    ) -> bool:
        self._load_ok = False
        if not os.path.isfile(file_path):
            print(f"AHA TXT 不存在: {file_path}")
            return False

        self._file_size = os.path.getsize(file_path)
        try:
            df = pd.read_csv(
                file_path,
                header=None,
                names=["ch1", "ch2", "ann"],
                usecols=[0, 1, 2],
                dtype={"ch1": "int32", "ch2": "int32", "ann": "string"},
                engine="c",
            )
        except ValueError:
            # 仅两列、无注释列
            df = pd.read_csv(
                file_path,
                header=None,
                names=["ch1", "ch2"],
                usecols=[0, 1],
                dtype={"ch1": "int32", "ch2": "int32"},
                engine="c",
            )
            df["ann"] = pd.Series(pd.NA, index=df.index, dtype="string")
        except Exception as e:
            print(f"AHA TXT 读取失败: {e}")
            return False

        n = len(df)
        if n == 0:
            print(f"AHA TXT 无有效采样: {file_path}")
            return False

        gain = float(gain_adu_per_mv) if gain_adu_per_mv else AHA_GAIN_ADU_PER_MV
        ch1 = df["ch1"].to_numpy(dtype=np.float64) / gain
        ch2 = df["ch2"].to_numpy(dtype=np.float64) / gain

        ann_series = df["ann"].fillna("").astype(str).str.strip()
        ann_series = ann_series.str.strip('"').str.strip("'")
        mask = ann_series != ""
        ann_index = np.flatnonzero(mask.to_numpy())
        ann_label = ann_series.iloc[ann_index].tolist() if len(ann_index) else []

        names = list(lead_name) if lead_name else list(AHA_LEAD_NAMES)
        if len(names) < 2:
            names = list(AHA_LEAD_NAMES)

        self._file_path = file_path
        self._sample_rate_hz = int(sample_rate_hz)
        self._gain_adu_per_mv = gain
        self._lead_name = names[:2]
        self._seconds = n / float(self._sample_rate_hz)
        self._ch_mv = [ch1, ch2]
        self._ann_index = ann_index.astype(np.int64, copy=False)
        self._ann_label = ann_label
        self._load_ok = True
        return True

    def get_load_ok(self) -> bool:
        return self._load_ok

    def get_file_path(self) -> str:
        return self._file_path

    def get_file_size(self) -> int:
        return self._file_size

    def get_sample_rate_hz(self) -> int:
        return self._sample_rate_hz

    def get_gain_adu_per_mv(self) -> float:
        return self._gain_adu_per_mv

    def get_lead_name(self) -> list[str]:
        return self._lead_name

    def get_channel_num(self) -> int:
        return 2 if self._load_ok else 0

    def get_sample_count(self) -> int:
        return int(self._ch_mv[0].shape[0]) if self._ch_mv else 0

    def get_seconds(self) -> float:
        return self._seconds

    def get_channel_mv(self, channel: int) -> np.ndarray:
        return self._ch_mv[channel]

    def get_annotations(self) -> list[tuple[int, str]]:
        return list(zip(self._ann_index.tolist(), self._ann_label))

    def get_ann_index(self) -> np.ndarray:
        return self._ann_index

    def get_ann_label(self) -> list[str]:
        return self._ann_label


if __name__ == "__main__":
    file_path = os.path.join("database", "aha_txt", "1001.txt")
    print(f"正在解析文件: {file_path}")
    aha = EcgFileAhaTxt()
    ok = aha.load(file_path)
    if not ok:
        print(f"文件加载失败，文件路径：{file_path}")
        raise SystemExit(1)
    duration = seconds_to_hms_str(int(aha.get_seconds()))
    print(
        f"文件加载成功，采样率：{aha.get_sample_rate_hz()}Hz，"
        f"通道数：{aha.get_channel_num()}，导联：{aha.get_lead_name()}，"
        f"点数：{aha.get_sample_count()}，时长：{duration}，"
        f"注释：{len(aha.get_ann_label())}"
    )
    labels = sorted(set(aha.get_ann_label()))
    print(f"注释种类：{labels}")
    if aha.get_ann_label():
        i0 = int(aha.get_ann_index()[0])
        t0 = i0 / aha.get_sample_rate_hz()
        print(f"首条注释：index={i0}, t={seconds_to_hmss_str(t0)}, {aha.get_ann_label()[0]}")
