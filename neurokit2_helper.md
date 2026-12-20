<!-- neurokit2_helper.md -->

一、使用滤波器：
1、ecg 滤波
    neurokit2.ecg.ecg_clean
    "ECG_NeuroKit" : nk.ecg_clean(ecg, sampling_rate=250, method="neurokit"),
    "ECG_BioSPPy" : nk.ecg_clean(ecg, sampling_rate=250, method="biosppy"),
    "ECG_PanTompkins" : nk.ecg_clean(ecg, sampling_rate=250, method="pantompkins1985"),
    "ECG_Hamilton" : nk.ecg_clean(ecg, sampling_rate=250, method="hamilton2002"),
    "ECG_Elgendi" : nk.ecg_clean(ecg, sampling_rate=250, method="elgendi2010"),
    "ECG_EngZeeMod" : nk.ecg_clean(ecg, sampling_rate=250, method="engzeemod2012"),
    "ECG_VG" : nk.ecg_clean(ecg, sampling_rate=250, method="vg"),
    "ECG_TC" : nk.ecg_clean(ecg, sampling_rate=250, method="templateconvolution")

2、rsp 滤波
    neurokit2.rsp.rsp_clean
    "RSP_Khodadad2018": nk.rsp_clean(rsp, sampling_rate=50, method="khodadad2018"),
    "RSP_BioSPPy": nk.rsp_clean(rsp, sampling_rate=50, method="biosppy"),
    "RSP_Hampel": nk.rsp_clean(rsp, sampling_rate=50, method="hampel", threshold=3)

3、ppg/pleth 滤波
    neurokit2.ppg.ppg_clean
    ppg_elgendi = nk.ppg_clean(ppg, method='elgendi')

    ppg_nabian = nk.ppg_clean(ppg, method='nabian2018', heart_rate=75)

    ppg_langevin = nk.ppg_clean(ppg, method='langevin2021')

二、心电分析：

三、HRV分析：

