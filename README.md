# Chorus Scoring — 现场比赛评分、PK 投票与大屏展示系统

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-4c1)

基于 **Python + Flask + SQLite** 的轻量级、零外网依赖的现场比赛评分与大屏展示系统。最初面向校园合唱比赛设计，现已完全通用化——支持自定义比赛名称、1–10 个场次（可混排「打分场」与「PK 对决场」）、自定义参赛对象称谓（班级 / 选手 / 队伍）、自定义奖项档次与名额，并支持**局域网内手机/平板实时打分、导播台一键切换算分规则、大屏实时亮分与颁奖展示**。

---

## 目录

- [界面预览](#界面预览)
- [系统架构与现场联机拓扑](#系统架构与现场联机拓扑)
- [核心功能亮点](#核心功能亮点)
- [详细部署指南](#详细部署指南)
  - [方式一：Windows 免安装便携包部署（推荐现场）](#方式一windows-免安装便携包部署推荐现场)
  - [方式二：Python 源码部署](#方式二python-源码部署)
  - [方式三：PyInstaller 打包为独立 EXE](#方式三pyinstaller-打包为独立-exe)
  - [方式四：局域网联机与防火墙配置（现场必看）](#方式四局域网联机与防火墙配置现场必看)
  - [高级配置：环境变量](#高级配置环境变量)
- [现场操作全流程（SOP）](#现场操作全流程sop)
- [CSV 批量导入格式规范](#csv-批量导入格式规范)
- [算分与奖项规则详解](#算分与奖项规则详解)
- [项目目录结构](#项目目录结构)
- [完整路由一览](#完整路由一览)
- [数据备份、更新与常见问题（FAQ）](#数据备份更新与常见问题faq)

---

## 界面预览

### 1. 现场亮分大屏（16:9 宽屏自适应）
支持按实际打分评委人数（1–10+ 人）自动调整卡片间距、字号与头像尺寸；支持自定义全局/分场次背景图、字体颜色、字号与是否显示评委头像。

![现场亮分大屏](docs/images/display_score.png)

### 2. 后台成绩汇总与算分方式实时切换
按场次自动汇总各评委打分、最终得分与实时奖项，右上角支持一键切换「直接平均 / 去最高最低」，点击每行「大屏」即可投屏亮分，支持一键导出带样式 Excel。

![后台成绩汇总](docs/images/results_session.png)

### 3. 颁奖展示大屏 & PK 1v1 对决大屏
| 颁奖展示大屏（同分晋高自动排奖） | PK 1v1 投票对决大屏 |
| :---: | :---: |
| ![颁奖展示大屏](docs/images/awards_tier.png) | ![PK 对决大屏](docs/images/pk_display.png) |

### 4. 评委手机端打分 & 系统首页
| 评委移动端打分界面 | 系统角色入口首页 |
| :---: | :---: |
| <img src="docs/images/judge_score_mobile.png" width="320" alt="评委移动端打分"> | ![系统首页](docs/images/home.png) |

### 5. 比赛基本设置（标题、场次、算分方式、导入模式、奖项）

![比赛基本设置](docs/images/admin_settings.png)

---

## 系统架构与现场联机拓扑

系统采用单机局域网 B/S 架构，**无需连接互联网，无需安装 MySQL/Redis**，只需一台主机电脑开启局域网 Wi-Fi 即可同时支撑评委手机打分、导播后台控场与投影大屏展示。

```mermaid
flowchart LR
    subgraph Judges["评委端（手机 / 平板浏览器）"]
        J1["评委 1"]
        J2["评委 2"]
        JN["评委 N"]
    end

    subgraph Host["现场导播主机（局域网 IP:5000）"]
        App["Flask Web 服务 (app.py / launcher.py)"]
        DB[("SQLite 数据库\nchorus.db")]
        Uploads["本地静态资源\nstatic/uploads/"]
        App <--> DB
        App <--> Uploads
    end

    subgraph Screens["展示与控场端"]
        Admin["导播管理后台\n/admin/results/1"]
        Display["亮分大屏\n/display/<id>"]
        Awards["颁奖 / PK 大屏\n/awards · /pk/display"]
    end

    J1 -- "HTTP 局域网打分" --> App
    J2 -- "HTTP 局域网打分" --> App
    JN -- "HTTP 局域网打分" --> App
    App --> Admin
    App --> Display
    App --> Awards
```

---

## 核心功能亮点

- **全局实时切换算分逻辑**：随时在「比赛基本设置」或「成绩汇总」页切换 **直接取平均（`average`）** / **去最高最低取平均（`trimmed`）**，所有原始评委打分保留不变，大屏、汇总表、颁奖排名、Excel 导出同步即时重算。
- **亮分大屏自适应布局**：根据实际评委人数（1–3 人、4 人、5 人、6–7 人、8–9 人、10+ 人）自动调节间距、卡片宽度、头像尺寸与字号，评委少时不扎堆、评委多时不裁切；画面干净无多余划掉/变暗特效。
- **多场次混排（打分 + PK）**：支持 1–10 个场次，每场可独立设为「评分模式」或「PK 投票模式」；PK 场支持跨场次复用选手配对、录票自动判胜（平票清空）及后台手动指定晋级。
- **同分晋高自动排奖**：支持自定义任意数量奖项档次与名额，自动按四舍五入两位小数排名，遇边界同分自动并入更高奖项并顺延扣减下一档名额。
- **批量导入与头像自动裁剪**：支持「班级模式」与「选手模式」CSV 批量导入，内置 UTF-8 / GB18030 / UTF-16 自动解码兼容 Excel 导出；评委头像上传时自动居中裁剪为 480×480 JPEG。
- **一键导出与安全清空**：支持导出带表头样式、冻结首行与列宽自适应的 `.xlsx` 成绩矩阵，以及含全部评委打分明细的 `.csv`；支持输入确认码 `CLEAR` 分模块清空数据（保留系统设置）。
- **桌面 GUI 控制台 + EXE 打包**：内置 Tkinter 控制台 `launcher.py`，支持图形化启停、改端口、看日志，也可通过 PyInstaller 一键打包为 Windows 独立可执行程序。

---

## 详细部署指南

### 环境要求

- **Python 版本**：**最低 Python 3.10**（`launcher.py` 使用了 Python 3.10 联合类型注解 `X | Y`，且新版 Pillow 12.x 要求 Python 3.10+）。
- **核心依赖**：`flask`、`pillow`、`openpyxl`（SQLite 为 Python 标准库，无需额外安装）。
- **浏览器**：评委端与展示端支持任意现代浏览器（Chrome / Edge / Safari / 微信内置浏览器等）。

---

### 方式一：Windows 免安装便携包部署（推荐现场）

如果现场电脑没有安装 Python，直接使用打包好的便携包（含独立 Python 3.10.10 运行环境）：

1. 将便携压缩包（如 `chorus_scoring_portable.zip`）拷贝到目标电脑并解压到任意目录（**建议路径不含特殊符号**，如 `D:\chorus_scoring\`）。
2. 双击目录中的 **`run.bat`**。
   - 脚本会自动清理占用 5000 端口的残留进程；
   - 使用内置 `python\python.exe` 启动 `app.py`；
   - 1 秒后自动弹出浏览器打开管理后台 `http://127.0.0.1:5000/admin`。
3. 保持黑色命令行窗口打开（**关闭窗口即停止服务**）。

---

### 方式二：Python 源码部署

适合开发调试、Linux/macOS 主机或已安装 Python 3.10+ 的电脑：

#### 1. 获取源码
```bash
git clone https://github.com/tuyaosheng/chorus_scoring.git
cd chorus_scoring
```

#### 2. 创建虚拟环境并安装依赖
```bash
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install flask pillow openpyxl

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
pip install flask pillow openpyxl
```

#### 3. 启动服务（二选一）

- **命令行直接启动**：
  ```bash
  python app.py
  ```
  服务监听 `0.0.0.0:5000`，自动打开 `http://127.0.0.1:5000/admin`。

- **图形化控制台启动（推荐 Windows 现场操作）**：
  ```bash
  python launcher.py
  ```
  在图形窗口中可自由修改端口号（默认 `5000`），点击「▶ 启动服务」「■ 停止服务」「打开管理后台」并实时查看运行日志。

---

### 方式三：PyInstaller 打包为独立 EXE

如需分发给不懂命令行的老师/导播在 Windows 上双击即用：

```bash
pip install pyinstaller
```

然后双击运行 `build_exe.bat`，或在命令行执行：

```bash
pyinstaller chorus_scoring.spec
```

- 打包产物位于 `dist/chorus_scoring/chorus_scoring.exe`。
- 将整个 `dist/chorus_scoring/` 文件夹拷贝到目标电脑即可运行。
- **数据持久化位置**：模板和内置静态资源已打包在程序内部，运行时生成的 `chorus.db` 和上传的图片 `static/uploads/` 会自动保存在 **exe 同级目录**，方便赛后拷贝归档。

---

### 方式四：局域网联机与防火墙配置（现场必看）

现场比赛时，评委通常用手机/平板给主机电脑打分，请按以下步骤配置局域网：

#### 1. 确保在同一局域网
- 导播电脑与所有评委手机/平板连接到**同一个 Wi-Fi 路由器**（如果校园网开启了「AP 隔离 / 客户端隔离」，建议现场自备一台便携路由器或用导播电脑/手机开启热点）。

#### 2. 查看导播电脑的局域网 IP
在导播电脑打开命令行（CMD 或 PowerShell）执行：
```powershell
ipconfig
```
找到当前已连接网卡（如 `无线局域网适配器 WLAN` 或 `以太网`）下的 **IPv4 地址**，例如 `192.168.1.100`。

#### 3. 放行 Windows 防火墙 5000 端口
如果手机打不开网页，通常是 Windows 防火墙拦截了入站请求。用**管理员身份**打开 PowerShell 执行一条命令即可放行：

```powershell
New-NetFirewallRule -DisplayName "Chorus Scoring 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow
```

> 也可以在「Windows Defender 防火墙 → 允许应用或功能通过防火墙」中勾选 `python.exe`（专用与公用网络）。

#### 4. 分发评委访问地址
- 评委手机浏览器访问：`http://192.168.1.100:5000/judge/select`（将 IP 替换为实际 IPv4 地址）。
- 建议提前将该地址生成二维码打印贴在每个评委席位上，扫码直达。

#### 5. 修改默认端口（如 5000 端口被占用）
- 使用 `launcher.py`：直接在界面「端口」输入框修改（如改为 `8080`）再点启动。
- 使用 `app.py`：修改 [app.py](app.py) 最底部 `port = 5000` 为目标端口后重新启动。

---

### 高级配置：环境变量

程序支持通过环境变量指定数据持久化目录（适合单机同时管理多场比赛或自动化测试）：

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `CHORUS_BASE_DIR` | 数据库 `chorus.db` 与上传目录 `static/uploads/` 的根目录 | 源码目录（打包后为 exe 所在目录） |
| `CHORUS_BUNDLE_DIR` | 只读模板 `templates/` 与内置 `static/` 目录 | 源码目录（打包后为 `sys._MEIPASS`） |

示例（隔离运行一场新比赛）：
```powershell
$env:CHORUS_BASE_DIR = "D:\competitions\2026_finals"
python app.py
```

---

## 现场操作全流程（SOP）

```mermaid
flowchart TD
    S1["1. 赛前配置\n设置标题/场次/算分方式/奖项"] --> S2["2. 导入名单与评委\nCSV 批量导入 + 分配场次 + 上传头像"]
    S2 --> S3["3. 视觉与投屏调试\n上传背景图 + 调整大屏字号颜色"]
    S3 --> S4["4. 现场打分 / PK 录票\n评委手机扫码打分（支持修改重提）"]
    S4 --> S5["5. 实时亮分\n成绩汇总页点『大屏』逐个亮分"]
    S5 --> S6["6. 颁奖与归档\n全屏颁奖展示 + 导出 Excel/CSV + 备份 chorus.db"]
```

1. **赛前配置（`/admin/competition_settings`）**：填写比赛标题、参赛者称谓（如「班级」「选手」）、场次数与各场模式（评分 / PK）、选择算分方式（直接平均 / 去最高最低）、配置奖项名称与名额。
2. **录入名单与评委（`/admin/import`）**：下载 CSV 模板填写后批量导入；或在「参赛对象管理」「评委管理」中手动维护，确认每位评委的「参与场次」勾选正确。
3. **配置视觉（`/admin/upload_bg`、`/admin/awards_bg`、`/admin/display_settings`）**：上传亮分背景图（支持按场次单独设置）与各奖项颁奖背景图，调试大屏字号与颜色。
4. **彩排联调**：用 2–3 台手机模拟评委打分，在导播电脑打开「成绩汇总」（`/admin/results/1`）确认分数实时刷新、大屏亮分正常；彩排结束后在「批量导入」页底部输入 `CLEAR` 清空测试评分。
5. **正式比赛**：评委按节目顺序打分；导播在「成绩汇总」页实时核对每场已打分人数，点击对应行的「大屏」投屏亮分（可用右下角 `‹` / `›` 箭头直接切换上一个/下一个）。
6. **颁奖与归档**：全部打分完成后，点击「🏆 颁奖展示」按左右箭头从低到高依次揭晓各奖项；赛后点击「📤 导出 Excel」保存成绩汇总表，并备份 `chorus.db`。

---

## CSV 批量导入格式规范

后台 `/admin/import` 提供一键下载 UTF-8 BOM 模板（Excel 直接打开不乱码），上传时自动兼容 `UTF-8`、`GB18030/GBK`、`UTF-16` 编码。

### 1. 参赛对象导入

- **班级模式**（设置中 `import_mode = class`）：

| 名称（必填） | 场次（选填） | 出场顺序（选填） | 节目名称（选填） |
| --- | --- | --- | --- |
| 初一(1)班 | `1` | `1` | 我和我的祖国 |
| 初一(2)班 | `1,2` | `2` | 歌唱祖国 |
| 初一(3)班 | `all` | `3` | 星辰大海 |
| 初一(4)班 | *(留空)* | | *(进入待分配池)* |

- **选手模式**（设置中 `import_mode = person`）：列名为 `班级`、`姓名`、`场次`、`出场顺序`、`节目名称`，导入后自动拼接为 `班级 姓名`。
- **场次字段语法**：
  - `1`：分配到第 1 场
  - `1,2`：同时分配到第 1、2 场（生成两条独立记录）
  - `all`：分配到所有已启用的场次
  - 留空：放入「待分配池」（`session=0`），后续可在后台随时一键分配到指定场次

### 2. 评委导入

| 姓名（必填） | 参与场次（选填） | 头像文件名（选填） |
| --- | --- | --- |
| 张明 | `1,2` | `judge1.jpg` |
| 李华 | `1` | `judge2.png` |
| 王芳 | *(留空默认全部场次)* | |

> 上传评委 CSV 时可同时多选对应头像图片一并上传，系统会自动按文件名匹配并居中裁剪为 480×480 圆形头像素材。

---

## 算分与奖项规则详解

### 1. 算分规则（`score_calc_mode`）

假设某班 5 位评委打分为：`[91.0, 93.5, 94.8, 95.2, 96.4]`：
- **直接取平均（`average`）**：`(91.0 + 93.5 + 94.8 + 95.2 + 96.4) / 5 = 94.18`
- **去最高最低取平均（`trimmed`）**：去掉 1 个最高分 `96.4` 和 1 个最低分 `91.0`，计算 `(93.5 + 94.8 + 95.2) / 3 = 94.50`
- **边界保护**：
  - 有效评委打分 $\le 2$ 人时，即使处于 `trimmed` 模式也会自动退化为直接取平均，避免除以 0。
  - 若出现多个并列最高分或并列最低分，只各剔除 1 个。

### 2. 奖项分配规则（同分晋高）

系统按最终得分**四舍五入保留两位小数**降序排列，从最高奖项开始按名额分配：
- 假设特金奖名额 3 名、一等奖名额 7 名，前 5 名分数为：`96.00, 95.50, 95.00, 95.00, 94.20`。
- 第 3 名与第 4 名同为 `95.00`，两人**均晋入特金奖**（特金奖共 4 名），同时下一档一等奖名额自动由 7 名压缩为 `7 - 1 = 6` 名。

---

## 项目目录结构

```text
chorus_scoring/
├── app.py                     # Flask 主程序（路由、数据库初始化、算分/颁奖/PK/导入导出）
├── launcher.py                # Tkinter 图形化控制台（启停服务、改端口、看日志）
├── templates/                 # Jinja2 服务端渲染页面模板
│   ├── base.html              # 公共基础布局与样式
│   ├── home.html              # 系统入口首页
│   ├── judge_*.html           # 评委选人、选场次、列表、移动端打分页
│   ├── display_score.html     # 亮分大屏（评委人数自适应）
│   ├── awards_tier.html       # 颁奖展示大屏
│   ├── pk_*.html              # PK 录票与 1v1 对决大屏
│   └── admin_*.html           # 比赛设置、选手/评委管理、成绩汇总、导入、背景上传
├── static/
│   ├── avatar_cropper.js      # 前端评委头像交互式裁剪组件
│   └── uploads/               # 运行时上传目录（背景图、评委头像，不入 Git）
├── docs/
│   └── images/                # README 界面预览截图
├── chorus.db                  # SQLite 运行时数据库（首次启动自动创建，不入 Git）
├── chorus_scoring.spec        # PyInstaller 打包配置
├── build_exe.bat              # Windows 一键打包脚本
├── run.bat                    # Windows 便携包一键启动脚本
├── AGENTS.md                  # 开发者与 AI Agent 架构协作指南
└── README.md                  # 项目说明文档
```

---

## 完整路由一览

| 模块 | 路径 | 方法 | 说明 |
| --- | --- | --- | --- |
| 公共首页 | `/` | GET | 评委评分 / 后台管理双入口 |
| 评委登录 | `/judge/select`、`/judge/session` | GET/POST | 选择评委姓名与场次（校验场次权限） |
| 评委打分 | `/judge/classes`、`/judge/score/<class_id>` | GET/POST | 查看本场列表、提交/修改 0–100 总分 |
| PK 录票 | `/judge/pk/list`、`/judge/pk/vote/<class_id>` | GET/POST | PK 场次选手列表与票数录入 |
| 亮分大屏 | `/display/<class_id>` | GET | 全屏展示评委得分与最终得分（含前后切换） |
| 颁奖大屏 | `/awards/<session_no>`、`/awards/<session_no>/<tier>` | GET | 分场次分奖项全屏颁奖页 |
| PK 大屏 | `/pk/display/<match_id>` | GET | 1v1 对决票数与晋级大屏 |
| 后台首页 | `/admin` | GET | 管理后台总导航 |
| 比赛设置 | `/admin/competition_settings` | GET/POST | 标题、称谓、场次、算分方式、导入模式、奖项 |
| 算分快捷切换 | `/admin/set_score_mode` | POST | 成绩汇总页一键实时切换全局算分方式 |
| 成绩汇总 | `/admin/results`、`/admin/results/<session_no>` | GET | 实时评分矩阵、奖项预览、大屏跳转 |
| 数据导出 | `/admin/export_matrix/<session_no>`、`/admin/export_scores` | GET | 导出格式化 Excel 矩阵 / 全量 CSV 明细 |
| 选手管理 | `/admin/classes/<session_no>`、`/admin/class/<id>/edit` 等 | GET/POST | 增删改、行内改名、待分配池、跨场复制 |
| 评委管理 | `/admin/judges`、`/admin/judge/<id>/edit` 等 | GET/POST | 增删改评委、场次分配、头像上传与裁剪 |
| PK 管理 | `/admin/pk/<session_no>` | GET/POST | PK 配对、后台改票、手动指定/取消晋级 |
| 批量导入/清空 | `/admin/import`、`/admin/import/classes`、`/admin/import/judges`、`/admin/clear_data` | GET/POST | CSV 导入、模板下载、带确认码清空数据 |
| 视觉设置 | `/admin/display_settings`、`/admin/upload_bg`、`/admin/awards_bg` | GET/POST | 大屏字号颜色、场次背景图、奖项背景图 |

---

## 数据备份、更新与常见问题（FAQ）

### 如何备份或迁移比赛数据？
系统的全部持久化数据只包含两处：
1. 根目录下的 **`chorus.db`**（所有设置、评委、选手、打分、PK 记录）
2. **`static/uploads/`** 文件夹（上传的大屏背景图、颁奖背景图、评委头像）

赛后或换电脑时，直接复制这两项即可完整迁移。

### 常见问题排查

1. **评委手机打不开网页怎么办？**
   - 确认手机和电脑连的是同一个 Wi-Fi，且路由器未开启「AP 隔离」。
   - 检查电脑是否已按上文放行 Windows 防火墙 5000 端口。
   - 用 `ipconfig` 确认电脑 IPv4 地址没有变化。
2. **有评分记录后，还能修改评委姓名或更换头像吗？**
   - **可以**。打分表按评委 ID 关联，点评委管理中的「编辑」改名/换头像不会丢失任何分数；**切勿删除评委后再新建**（删除评委会连带删除其所有评分）。
3. **如何自定义亮分大屏底部栏或遮罩透明度？**
   - 打开 `templates/display_score.html`，第 17 行 `.overlay` 控制整张背景图的暗度遮罩，`.bottom-bar` 控制底部导航栏背景，修改保存后直接刷新浏览器即可生效，无需重启服务。
4. **如何从旧版本平滑升级？**
   - 备份好原有的 `chorus.db` 和 `static/uploads/`，用新版代码覆盖 `app.py`、`templates/`、`static/avatar_cropper.js` 后重启即可，系统启动时 `init_db()` 会自动幂等补齐新增的设置项和字段，不会破坏旧数据。
