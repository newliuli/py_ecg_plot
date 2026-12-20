# dpg_app.py

from dialog import tick_dialog_jobs
from data_source import DataSource
from ecg_helper import TotalCounter
import dearpygui.dearpygui as dpg
import os

class DpgAppBase:


    def __init__(self,app_name:str,app_version:str,app_date:str,app_author:str=None,app_home:str=None):
        self._APP_VERSION = app_version
        self._APP_NAME = f'{app_name} (v{self._APP_VERSION}) '
        self._APP_DATE = app_date
        self._APP_AUTHOR = app_author
        self._APP_HOME = app_home
        print(f"DpgAppBase __init__")
        print(f"app_name: {app_name}, app_version: {app_version}, app_date: {app_date}, app_author: {app_author}, app_home: {app_home}")
        print(f"self._APP_NAME: {self._APP_NAME}")
        print(f"self._APP_VERSION: {self._APP_VERSION}")
        print(f"self._APP_DATE: {self._APP_DATE}")
        print(f"self._APP_AUTHOR: {self._APP_AUTHOR}")
        print(f"self._APP_HOME: {self._APP_HOME}")
    def _build_ui(self):
        pass
    # def _update(self):
    #     pass
    def _update_fps(self, value:float):
        pass
    def _destroy(self):
        pass
    def _update(self, width:int, height:int):
        pass
    def open_file(self, data_source:DataSource|None=None):
        pass


#用于测试和调试EcgPlot运行效果，维持dpg窗口运行
class DpgApp:
    _APP_VERSION = '0.0.0'
    _APP_NAME = f'DpgAppDemo (v{_APP_VERSION}) '
    _APP_DATE = '20261208'
    _APP_AUTHOR = 'Liu Chang'
    _APP_HOME = 'https://github.com/newliuli/py_ecg_plot'
    _DEFAULT_WINDOW_WIDTH = 1024  # 默认窗口宽度 单位像素
    _DEFAULT_WINDOW_HEIGHT = 768  # 默认窗口高度 单位像素


    _chinese_font = None

    _dpg_app_base: DpgAppBase
    _frame_counter: TotalCounter
    _window_tag: str
    _window_width: int
    _window_height: int
    def __init__(self,app_base:DpgAppBase):
        self._dpg_app_base = app_base
        self._APP_NAME = app_base._APP_NAME
        self._APP_VERSION = app_base._APP_VERSION
        self._APP_DATE = app_base._APP_DATE
        self._APP_AUTHOR = app_base._APP_AUTHOR
        self._APP_HOME = app_base._APP_HOME
        self._window_tag = "main_window"
        self._window_width = 0
        self._window_height = 0
        self._frame_counter = TotalCounter("frame_counter", 1000)
        self._frame_counter.setCallback(self._update_frame_counter)
        pass
    def _update_frame_counter(self, frame_count: float):
        print(f"frame_count: {frame_count:.1f}")
        self._dpg_app_base._update_fps(frame_count)
        pass
    def _build_ui(self):
        
        self._dpg_app_base._build_ui()
        pass

    def _destroy(self):
        self._dpg_app_base._destroy()
        pass
    def _update(self):
        width, height = dpg.get_item_rect_size(self.get_window_tag())
        
        if width is None or height is None:
            return
        if width != self._window_width or height != self._window_height:
            self._window_width = width
            self._window_height = height
            print(f"tag: {self.get_window_tag()}, width: {width}, height: {height}")
        self._frame_counter.countNum(1)
        tick_dialog_jobs()
        self._dpg_app_base._update(width, height)
        pass


    def get_window_tag(self) -> str:
            return self._window_tag
    def font_registry(self):
        # 添加中文字体支持
        self._chinese_font = None
        with dpg.font_registry():
            # 尝试加载系统中文字体（按优先级尝试多个字体）
            font_paths = [
                "C:/Windows/Fonts/msyh.ttc",      # 微软雅黑
                "C:/Windows/Fonts/simhei.ttf",    # 黑体
                "C:/Windows/Fonts/simsun.ttc",    # 宋体
                "C:/Windows/Fonts/msyh.ttf",      # 微软雅黑（备用）
                "C:/Windows/Fonts/simkai.ttf",    # 楷体
            ]

            for font_path in font_paths:
                try:
                    if os.path.exists(font_path):
                        # first argument ids the path to the .ttf or .otf file
                        self._chinese_font = dpg.add_font(font_path, 16)
                        dpg.add_font_range_hint(
                            dpg.mvFontRangeHint_Chinese_Full,
                            parent=self._chinese_font
                        )
                        print(f"成功加载中文字体: {font_path}")
                        break
                except Exception as e:
                    print(f"加载字体 {font_path} 失败: {e}")
                    continue

            if not self._chinese_font:
                print("警告: 未能加载中文字体，中文可能显示异常")

    def run(self,data_source:DataSource|None=None):
        dpg.create_context()
        dpg.configure_app(
            anti_aliased_lines=True,
            anti_aliased_lines_use_tex=True,  # 细线时更明显
            anti_aliased_fill=True,
        )
        self.font_registry()

        # 创建视口，设置适应窗口大小
        dpg.create_viewport(
            title=self._APP_NAME,
            width=self._DEFAULT_WINDOW_WIDTH,
            height=self._DEFAULT_WINDOW_HEIGHT,
            x_pos=100,
            y_pos=100,
            resizable=True,  # 允许调整大小
            vsync=True,      # 启用垂直同步
            always_on_top=False,
            decorated=True,
            clear_color=[0.2, 0.2, 0.2, 1.0]
        )

        # 创建主窗口，设置为填满整个视口
        with dpg.window(label=self.get_window_tag(), tag=self.get_window_tag()) as main_window:
            # 设置窗口属性
            # dpg.configure_item("main_window",
            #           no_title_bar=True,  # 隐藏标题栏
            #           no_scrollbar=True,  # 隐藏滚动条
            #           no_move=True,       # 禁止移动
            #           no_resize=True,     # 禁止调整大小
            #           no_collapse=True,   # 禁止折叠
            #           no_close=True)      # 禁止关闭
            self._build_ui()

        with dpg.theme() as main_window_theme:
            with dpg.theme_component(dpg.mvWindowAppItem):
                # dpg.add_theme_color(
                #     dpg.mvThemeCol_WindowBg,
                #     BASIC_COLORS["灰色"]
                # )
                # dpg.add_theme_color(
                #     dpg.mvThemeCol_WindowBg,
                #     (255, 255, 255, 255),
                # )
                dpg.add_theme_style(
                    dpg.mvStyleVar_WindowBorderSize,
                    0,
                    category=dpg.mvThemeCat_Core
                )
                dpg.add_theme_style(
                    dpg.mvStyleVar_WindowPadding,
                    0,
                    0,
                    category=dpg.mvThemeCat_Core
                )
            # with dpg.theme_component(dpg.mvAll):
            #     # menu_bar 背景白色
            #     dpg.add_theme_color(
            #         dpg.mvThemeCol_MenuBarBg,
            #         BASIC_COLORS["灰色"],
            #         category=dpg.mvThemeCat_Core
            #     )
            #     # menu_bar / menu / menu_item 文字黑色
            #     dpg.add_theme_color(
            #         dpg.mvThemeCol_Text,
            #         (0, 0, 0, 255),
            #         category=dpg.mvThemeCat_Core
            #     )
            #     # 下拉菜单背景白色
            #     dpg.add_theme_color(
            #         dpg.mvThemeCol_PopupBg,
            #         (255, 255, 255, 255),
            #         category=dpg.mvThemeCat_Core
            #     )
            #     # 鼠标悬停菜单项背景
            #     dpg.add_theme_color(
            #         dpg.mvThemeCol_HeaderHovered,
            #         (230, 230, 230, 255),
            #         category=dpg.mvThemeCat_Core
            #     )
            #     # 点击菜单项背景
            #     dpg.add_theme_color(
            #         dpg.mvThemeCol_HeaderActive,
            #         (210, 210, 210, 255),
            #         category=dpg.mvThemeCat_Core
            #     )
        dpg.bind_item_theme(self.get_window_tag(), main_window_theme)    
        # 设置主窗口填满整个视口
        dpg.set_primary_window(self.get_window_tag(), True)

        dpg.setup_dearpygui()
        # 绑定中文字体
        if self._chinese_font:
            dpg.bind_font(self._chinese_font)

        dpg.show_viewport()
        if data_source is not None:
            self._dpg_app_base.open_file(data_source)

        # dpg.start_dearpygui()
        while dpg.is_dearpygui_running():
            self._update()
            dpg.render_dearpygui_frame()

        self._destroy()
        dpg.destroy_context()


if __name__ == "__main__":
    ecg_plot_app = DpgApp(DpgAppBase("DpgAppDemo", "0.12.0", "20261208"))
    ecg_plot_app.run()




# 1512*1140
#990，711