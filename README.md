# 划词即译（Windows 桌面全局翻译）

跨 App 全局热键触发的中英互译工具，带系统托盘、可视化设置面板、开机自启开关。默认使用免费的 MyMemory 接口，无需配置 Key，开箱即用。

## 下载与使用

从本仓库 **Releases** 页面下载 `划词即译.exe`，双击即可运行。单文件、无黑窗口、不依赖 Python 环境。

启动后右下角托盘出现蓝色「译」图标，程序常驻后台。

**单实例保护**：重复双击只会有一个实例运行，不会开多个占后台、也不会有多个托盘图标。连按热键在翻译进行中时会被忽略，避免重复请求。

**首次启动**会自动弹出设置面板；保存一次后，以后启动不再弹出（仍可随时从托盘图标或浮窗上的「设置」按钮打开）。

不想装 exe？也可以按下方「源码运行」直接用 Python 跑。

## 热键

| 热键 | 功能 |
|---|---|
| `Ctrl + Shift + T` | 翻译选中文本（自动判向） |

只有一个热键，简单不冲突。热键可在设置面板里改成任意组合。

**独占式热键**：按下后系统会先把这个组合键截给本工具，浏览器等应用不会同时响应（例如默认键在浏览器里不会重开标签页）。如果组合键已被其他程序占用，启动时会自动回退到默认键并提示；改成 `Ctrl+C`、`Shift+Z` 这类常见键时会弹出冲突提醒。默认键 `Ctrl+Shift+T` 在浏览器里是"重开标签页"，如果你不需要该功能，正好可以直接用。

## 托盘图标（右下角）

| 操作 | 效果 |
|---|---|
| **单击**图标 | 打开设置面板（Windows 标准行为） |
| **右键**图标 | 菜单：打开设置 / 退出 |

翻译浮窗上也有「设置」按钮，三处都能进设置。

## 设置面板

打开后居中显示、保持置顶，底部「保存 / 取消」按钮固定可见（不会滚没），按 `Esc` 或点右上角 ✕ 关闭。

图形界面配置，不用手写 JSON：

- 翻译热键（点一下按钮，直接按下组合键即可录制；Esc 取消）
- 翻译引擎（MyMemory / DeepL / Mock）
- DeepL API Key（密码框显示）
- 请求超时、最大字符数
- 浮窗初始位置
- **开机自动启动**（一键开关，写注册表）

新增设置项只需在 `core/settings_schema.py` 的 `FIELDS` 里加一条定义，界面自动生成一个控件，无需改 UI 代码。

## 工作流程

1. 在任意 App 选中文本
2. 按热键 → 模拟 Ctrl+C 捕获选区（无选区时回退到剪贴板手动复制的内容）
3. 浮窗显示"翻译中…"，然后显示译文
4. 点"复制译文"把译文放进剪贴板；按 `Esc` 关闭浮窗
5. 原剪贴板内容在捕获后自动还原，不会被悄悄覆盖

## 翻译引擎

| 引擎 | 配置值 | 说明 |
|---|---|---|
| **MyMemory**（默认） | `mymemory` | **免费、无需 Key、开箱即用**，约 5000 字符/天 |
| DeepL API Free | `deepl` | 质量更好，需 API Key；超时 5 秒，失败重试 1 次 |
| Mock | `mock` | 本地模拟，仅验证流程用 |

## 配置文件

**exe 版**：配置存在用户数据目录，不会在 exe 旁边生成文件：

```
%APPDATA%\CiyanTranslate\config.json
```

即 `C:\Users\<你的用户名>\AppData\Roaming\CiyanTranslate\config.json`。

来源码版升级时，旧位置（exe 同目录）的 `config.json` 会在首次启动自动复制过去，热键等设置不会丢；旧文件不会被程序删除。

源码版：`config.json` 放在项目目录。

推荐用设置面板改配置；也可以手动改 JSON，字段说明见 `config.example.json`。环境变量 `DEEPL_API_KEY` 优先级高于配置文件。

## 源码运行（开发）

需要 Python 3.10+（Windows）。建议直接把解释器设为**本机系统 Python**。

> **Python 3.13 注意**：不要在项目里新建虚拟环境（PyCharm 默认会建），否则 tkinter 找不到 `init.tcl`，启动时会报 `Can't find a usable init.tcl`。若必须使用虚拟环境，请设置环境变量：
> - `TCL_LIBRARY` = `<Python安装目录>\tcl\tcl8.6`
> - `TK_LIBRARY` = `<Python安装目录>\tcl\tk8.6`
>
> 若 PyCharm 弹窗提示安装依赖并报 `pywin32==306` 找不到，直接取消即可；用下面的命令行安装会自动选择可用版本。

```bash
pip install -r requirements.txt
python main.py                                  # 启动
python main.py --selftest                       # 自检
python -m unittest discover -s tests -v         # 27 项单元测试
```

重新打包成 exe：

```bash
python -m PyInstaller --onefile --noconsole --clean --name "划词即译" --icon app.ico --add-data "config.example.json;." main.py
```

产物在 `dist/划词即译.exe`（约 31 MB）。

## 项目结构

```
main.py              入口：事件循环、热键、翻译调度
core/                核心逻辑（不依赖界面）
  config.py          配置读写、路径与迁移
  clipboard.py       剪贴板保存/模拟复制/还原
  engine.py          三种翻译引擎（urllib 实现，无第三方网络库）
  detect.py          中英判向（17 行）
  errors.py          统一错误与提示文案
  hotkey.py          热键录制与格式化
  autostart.py       开机自启（注册表）
  settings_schema.py 设置字段定义表（加开关只改这里）
  single_instance.py 单实例锁
ui/                  界面层
  popup.py           翻译浮窗
  settings.py        设置面板
  tray.py            系统托盘
tests/test_core.py   27 项单元测试
```

## 当前状态与已知限制

- 托盘常驻、可视化设置、开机自启、翻译浮窗、三种引擎、中英判向、剪贴板保护、错误处理
- MyMemory 匿名额度约 5000 字符/天，超了会提示；自用足够
- 浮窗固定右下角起始，可拖动；"跟随选区坐标"未实现
- 自动划词弹窗、翻译历史未实现
- 远程桌面等不支持模拟复制的 App 需手动复制后按热键
- 改热键/引擎后需重启程序生效；改浮窗位置立即生效

## License

MIT — 见 [LICENSE](LICENSE)。可自由使用、修改、分发，需保留版权声明。
