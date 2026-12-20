<!-- hrvas_helper.md -->

主要使用hrvas库解决ibi预处理，筛选异常r波。上游 README 声明 GPLv3。本仓库不分发该库源码，安装后才启用「处理 → IBI 整理」。


“|”:原始数据
“+”：增加数据
“-”：删除数据
“o”：异常/伪差
“d”：去趋势

ecg_plot.py,菜单“处理”增加“IBI 整理”，调用显示IBI整理对话框，对话框内提供处理ibi数据的各种参数，可选项则用列表显示，需要包含detect_outliers，replace_outliers，detrend_ibi涉及的全部可选参数，detect_outliers得到的结果标记为“o”，replace_outliers得到的结果跟输入比较，增加的数据标记为“+”，减少的数据标记为“-”，默认detrend_ibi method=none，如果有设置值，则得到的数据标记为“d”。

调整clean_ibi符合以上功能实现