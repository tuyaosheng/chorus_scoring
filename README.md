# Chorus Scoring — 现场比赛评分与大屏展示系统

基于 **Python + Flask + SQLite** 的轻量级现场比赛评分、PK 投票与大屏展示系统。最初面向校园合唱比赛设计，现已通用化，支持自定义比赛标题、1–10 个场次（可混排评分场与 PK 场）、自定义参赛者称谓（如班级/选手/队伍）及自定义奖项档次。

---

## 核心特性

- **实时切换算分逻辑（全局生效）**
  - 支持两种算分模式：**直接取平均**（`average`）与 **去掉最高分和最低分取平均**（`trimmed`）。
  - 可在「比赛基本设置」或「成绩汇总」页顶部一键实时切换，**不影响已录入的评委原始分**，大屏、汇总表、颁奖排名、Excel 导出同步重算。
  - 当处于「去最高最低」模式且有效评委人数 $\ge 3$ 人时，最终得分自动剔除 1 个最高分与 1 个最低分（展示界面保持清爽，不添加划掉或变暗等特效）；有效评委人数 $\le 2$ 人时自动退化为全部评委取平均。
- **评委移动端打分**
  - 评委通过局域网浏览器选名、选场次即可打分（0–100 分，支持随时修改重提），自动校验评委场次权限。
- **评分模式 + PK 对决模式**
  - 每个场次可独立配置为「评分模式」或「PK 投票」模式。
  - PK 模式支持跨场次自由配对选手、录票自动判定晋级（平票清空）、后台手动指定晋级以及专属 PK 大屏。
- **现场大屏展示**
  - **亮分大屏**：全屏展示评委头像、姓名、各自打分与最终得分，支持按出场顺序一键切换上一个/下一个；支持自定义全局/分场次背景图、字体颜色及各项字号。
  - **颁奖大屏**：按最终得分自动排名并分配奖项，支持**同分晋高**规则（同分并入更高奖项，顺延扣减下一档名额），每个场次的每个奖项均可单独设置背景图。
- **完善的后台管理与数据流转**
  - 支持批量 CSV 导入参赛对象（班级模式 / 选手模式）和评委（含批量头像自动 480×480 居中裁剪），提供 UTF-8 BOM 模板下载，兼容 UTF-8 / GB18030 / UTF-16 编码。
  - 支持跨场次按勾选顺序复制选手、待分配池（`session=0`）、带确认码（`CLEAR`）的数据清空。
  - 支持按场次导出带样式的 Excel（`.xlsx`）汇总矩阵，以及全量评分明细 CSV。
- **开箱即用的桌面控制台与打包**
  - 内置 Tkinter 图形化控制台（`launcher.py`），可一键启停服务、修改端口、打开后台与查看日志。
  - 提供 PyInstaller 打包配置（`chorus_scoring.spec` + `build_exe.bat`），可打包为独立 Windows 可执行程序。

---

## 目录结构

```text
chorus_scoring/
├── app.py                     # Flask 主程序（路由、数据库初始化、算分/颁奖/PK/导入导出逻辑）
├── launcher.py                # Tkinter 图形化服务控制台（用于直接启动或打包 exe）
├── templates/                 # Jinja2 页面模板（首页、评委端、大屏端、PK 端、管理后台）
│   ├── base.html
│   ├── home.html
│   ├── judge_*.html           # 评委选人、选场次、列表、打分
│   ├── display_score.html     # 亮分大屏（支持最高/最低剔除标记）
│   ├── awards_tier.html       # 颁奖展示大屏
│   ├── pk_*.html              # PK 投票与大屏
│   └── admin_*.html           # 后台管理、设置、汇总、导入、背景上传
├── static/
│   ├── avatar_cropper.js      # 前端评委头像交互裁剪脚本
│   └── uploads/               # 运行时上传目录（背景图、评委头像，不纳入 Git）
├── chorus.db                  # SQLite 运行时数据库（首次启动自动创建，不纳入 Git）
├── chorus_scoring.spec        # PyInstaller 打包配置
├── build_exe.bat              # Windows 一键打包脚本
├── run.bat                    # Windows 便携式 Python 启动脚本
├── AGENTS.md                  # 面向开发者与 AI Agent 的架构与维护指南
└── README.md                  # 项目说明文档
```

---

## 环境要求与快速启动

### 1. 安装依赖

推荐使用 Python 3.10+：

```bash
pip install flask pillow openpyxl
```

如需打包为 Windows 可执行文件，额外安装：

```bash
pip install pyinstaller
```

### 2. 启动方式

**方式 A：直接运行 Web 服务**

```bash
python app.py
```

默认监听 `http://0.0.0.0:5000`，启动后会自动打开管理后台 `http://127.0.0.1:5000/admin`。

**方式 B：使用图形化控制台（推荐现场使用）**

```bash
python launcher.py
```

在窗口中可配置端口号、点击「启动服务 / 停止服务 / 打开管理后台」并实时查看日志。

**方式 C：打包为 Windows 可执行程序**

双击运行 `build_exe.bat`，或执行：

```bash
pyinstaller chorus_scoring.spec
```

输出目录为 `dist/chorus_scoring/`，运行时数据库 `chorus.db` 和上传文件 `static/uploads/` 会持久化保存在 exe 同级目录。

---

## 现场使用流程

1. **赛前配置（`/admin`）**
   - 进入「比赛基本设置」（`/admin/competition_settings`）：设置比赛标题、参赛者称谓、场次数与每场模式（评分 / PK）、**算分方式**（直接取平均 / 去最高最低取平均）以及奖项名称与名额。
   - 进入「批量导入」（`/admin/import`）或手动在「参赛对象管理」「评委管理」中录入名单，并给评委分配参与场次与头像。
   - 进入「背景图上传」与「大屏展示设置」调整投屏视觉效果。
2. **现场评分 / PK**
   - 评委用手机或平板访问局域网地址 `http://<电脑IP>:5000/judge/select`，选择自己姓名和当前场次后即可打分或录票。
3. **实时亮分与切换算分**
   - 导播在「成绩汇总」（`/admin/results/1`）查看各评委实时打分，点击对应行的「大屏」按钮投屏亮分。
   - 如需临时切换算分方式，可直接在「成绩汇总」页右上角点击 `直接平均` / `去最高最低` 一键切换，刷新大屏即可生效。
4. **颁奖展示与成绩归档**
   - 在「成绩汇总」页点击「颁奖展示」进入全屏颁奖页，按左右箭头依次揭晓各奖项。
   - 点击「导出 Excel」下载格式化成绩汇总表，或通过 `/admin/export_scores` 导出全量 CSV 明细。

---

## 算分与奖项规则

### 算分规则（`score_calc_mode`）
- **直接取平均（`average`）**：取本场已分配评委的所有有效打分求算术平均。
- **去最高最低取平均（`trimmed`）**：
  - 有效打分数 $\ge 3$：剔除 1 个最高分和 1 个最低分（存在并列极值时各只剔除 1 个），对剩余分数求算术平均。
  - 有效打分数 $\le 2$：自动退化为全部有效打分取平均，避免分母为 0。

### 奖项分配规则（同分晋高）
- 按最终得分四舍五入保留两位小数后降序排列。
- 从最高奖项开始依次按设定名额截取；若截止名次存在同分选手，则所有同分选手一并晋入该奖项，超出的名额自动从下一档奖项的名额中扣减。

---

## 主要路由一览

| 模块 | 路径 | 说明 |
| --- | --- | --- |
| 公共首页 | `/` | 角色入口页 |
| 评委端 | `/judge/select` → `/judge/session` → `/judge/classes` → `/judge/score/<id>` | 评委选人、选场次、查看列表与打分 |
| PK 评委端 | `/judge/pk/list`、`/judge/pk/vote/<class_id>` | PK 场次选手列表与票数录入 |
| 展示大屏 | `/display/<class_id>` | 现场亮分大屏 |
| 颁奖大屏 | `/awards/<session_no>`、`/awards/<session_no>/<tier>` | 分场次分奖项全屏展示 |
| PK 大屏 | `/pk/display/<match_id>` | 1v1 对决票数与晋级展示 |
| 后台首页 | `/admin` | 管理后台导航 |
| 比赛设置 | `/admin/competition_settings` | 标题、场次、算分方式、导入模式、奖项设置 |
| 算分快捷切换 | `POST /admin/set_score_mode` | 实时切换全局算分方式 |
| 成绩汇总与导出 | `/admin/results/<session_no>`、`/admin/export_matrix/<session_no>`、`/admin/export_scores` | 实时成绩矩阵、Excel 汇总导出、CSV 明细导出 |
| 名单与导入 | `/admin/classes/<session_no>`、`/admin/judges`、`/admin/import` | 选手/评委增删改、跨场复制、CSV 批量导入与数据清空 |
| PK 管理 | `/admin/pk/<session_no>` | PK 配对、改票、手动指定晋级 |
| 视觉设置 | `/admin/display_settings`、`/admin/upload_bg`、`/admin/awards_bg` | 大屏字号颜色、场次背景图与颁奖背景图 |
