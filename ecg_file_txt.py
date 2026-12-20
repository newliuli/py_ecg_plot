#处理txt文件

#类型1：（ecg.12bit.txt）
# 每行一次采样，一列一个通道数据，逗号间隔，数据无符号12bit整数，基线值2048，uv/bit：1

#sample：

#2044,2033,2080,2084,2067,2067,2054,2083
#2046,2035,2081,2084,2067,2068,2053,2085
#2047,2034,2080,2084,2067,2067,2053,2084

#类型2：(ecg.uv.txt)
#第一行 时间戳，utc时间，单位毫秒
#第二行采样率
#第三行开始，每行一个采样，逗号间隔，数据有符号整数，基线值0，单位uv

#sample：

#1489383577683
#500
#-58
#-43
#-43
#-43
#-29
#-29
#-29
#-29
#-43
#-43

#类型3：(ecg.aha.txt)文件



import os


ECG_FILE_LEAD_NAME_12IN = ["I","II","V1","V2","V3","V4","V5","V6"]
ECG_FILE_LEAD_NAME_12OUT = ["I","II","III","aVR","aVL","aVF","V1","V2","V3","V4","V5","V6"]
ECG_FILE_LEAD_NAME_DEFAULT = ["ECG"]



def bit_value_12bit_to_uv(bit_value: int,adc:float = 1) -> int:
    """
    将12位ADC值转换为微伏

    参数:
        bit_value: 12位ADC值（0-4095，通常以2048为中心）

    返回:
        微伏值
    """

    bit_value = bit_value & 0x0fff

    uv_value = int((bit_value - 2048) * adc)
    return uv_value


#文件加载到数据源


class EcgFileTxt12bit:
    _data: list[list[int]]
    _channel_num: int
    _sample_rate_hz: int
    _base_line: int
    _uv_per_bit: float
    _seconds:float
    _lead_name: list[str]
    _split_char: str
    _file_path: str
    _file_size: int
    _load_ok: bool
    def __init__(self):
        self._data = []
        self._channel_num = 0
        self._sample_rate = 0
        self._base_line = 2048
        self._uv_per_bit = 1
        self._lead_name = ["ECG"]
        self._seconds = 0
        self._load_ok = False
        self._file_size = 0
        pass
    def load(
        self, 
        file_path: str,
        split_char:str=',',
        sample_rate_hz:int=500,
        channel_num:int=1,
        lead_name:list[str] = ["ECG"]):




        data_list = []
        with open(file_path, 'r', encoding='utf-8') as f:
            self._file_size = os.path.getsize(file_path)
            channel_num = 0
            for line in f:
                line = line.strip()
                if not line:  # 跳过空行
                    continue

                try:
                    # 解析一行中的多个通道值
                    values_str = line.split(split_char)
                    channel_num = len(values_str)

                    if channel_num == 0:
                        continue

                    # 将12位ADC值转换为微伏
                    values_uv = []
                    for value_str in values_str:
                        bit_value = int(value_str.strip())
                        uv_value = bit_value_12bit_to_uv(bit_value)
                        
                        values_uv.append(uv_value)

                    data_list.append(values_uv)
                    
                except ValueError as e:
                    print(f"警告：跳过无效行 '{line}': {e}")
                    
        
        if len(data_list) == 0:
            self._load_ok = False
        else:
            self._load_ok = True
        if self._load_ok:
            self._data = data_list
            self._seconds = len(data_list) / sample_rate_hz
            self._channel_num = len(data_list[0])
            self._sample_rate_hz = sample_rate_hz
            self._lead_name = lead_name
            self._split_char = split_char
            self._file_path = file_path
            # print(f"文件加载成功，采样率：{sample_rate_hz}Hz，通道数：{channel_num}，导联数：{len(lead_name)}，文件路径：{file_path}")
        return self._load_ok
        
    def get_data(self):
        return self._data
    def get_sample_rate_hz(self):
        return self._sample_rate_hz
    def get_channel_num(self):
        return self._channel_num
    def get_lead_name(self):
        return self._lead_name
    def get_seconds(self):
        return self._seconds
    def get_load_ok(self):
        return self._load_ok
    def get_file_size(self):
        return self._file_size




if __name__ == "__main__":
    # 测试解析
    file_path = "12lead_500hz_12bit.ecg"

    print(f"正在解析文件: {file_path}")

    ecg_file_txt_12bit = EcgFileTxt12bit()
    ok = ecg_file_txt_12bit.load(file_path,lead_name=ECG_FILE_LEAD_NAME_12IN,channel_num=8)
    if not ok:
        print(f"文件加载失败，文件路径：{file_path}")
        exit()
    else:
        print(f"文件加载成功，采样率：{ecg_file_txt_12bit.get_sample_rate_hz()}Hz，通道数：{ecg_file_txt_12bit.get_channel_num()}，导联：{ecg_file_txt_12bit.get_lead_name()}，文件路径：{file_path}")
