# AGENTS.md — 开发者与 AI Agent 协作指南

本文档用于帮助开发者和 AI 编程助手快速理解 `chorus_scoring` 的架构设计、数据模型、核心算法及修改约定。

---

## 1. 项目概览与技术栈

- **后端**：Python 3.10+、Flask（单文件应用 `app.py`）、SQLite（内置 `sqlite3`，无 ORM）
- **前端**：Jinja2 服务端渲染模板（`templates/`）+ 原生 CSS/JS（无前端构建工具）
- **图像处理**：Pillow（`PIL.Image` / `ImageOps.fit`，用于评委头像自动裁剪）
- **数据导出**：`openpyxl`（格式化 `.xlsx` 矩阵导出）、标准库 `csv`（UTF-8 BOM CSV 导入导出）
- **桌面封装**：Tkinter 控制台 `launcher.py` + Werkzeug `make_server` + PyInstaller（`chorus_scoring.spec`）

---

## 2. 路径引导机制（开发 vs 打包）

`app.py` 与 `launcher.py` 同时支持源码直接运行和 PyInstaller 打包后的 exe 运行，修改路径相关代码时必须保持以下约定：

- `_bundle_dir`：只读资源目录（`templates/`、内置 `static/`）。打包后指向 `sys._MEIPASS`，开发时为当前目录，可通过环境变量 `CHORUS_BUNDLE_DIR` 覆盖。
- `BASE_DIR`：可写持久化目录（`chorus.db`、`static/uploads/`）。打包后指向 `os.path.dirname(sys.executable)`，可通过环境变量 `CHORUS_BASE_DIR` 覆盖（**编写自动化测试时强烈建议设置 `CHORUS_BASE_DIR` 指向临时目录，避免污染本地 `chorus.db`**）。
- 用户上传文件统一经由路由 `@app.route('/static/uploads/<path:filename>')` 从 `BASE_DIR/static/uploads` 提供，而非 Flask 默认静态目录。

---

## 3. 数据库表结构（SQLite：`chorus.db`）

数据库在 `app.py` 模块导入时自动调用 `init_db()` 初始化（幂等建表与字段迁移）。

| 表名 | 主要字段 | 说明 |
| --- | --- | --- |
| `judges` | `id`, `name`, `avatar`, `sessions` | 评委表；`sessions` 为逗号分隔场次号（如 `"1,2"`），由 `parse_sessions()` 解析为 `set[int]` |
| `classes` | `id`, `name`, `order_no`, `session`, `program_name` | 参赛对象表；`session=0` 表示“待分配池”，`1..N` 表示对应场次 |
| `scores` | `id`, `judge_id`, `class_id`, `total`, `pitch`, `rhythm`, `timbre`, `expression`, `overall`, `original_bonus` | 打分表，`UNIQUE(judge_id, class_id)`；目前前端仅录入 `total`，6 个分项字段保留备用 |
| `settings` | `key` (PK), `value` | 全局键值配置表，通过 `get_setting()` / `set_setting()` 读写 |
| `pk_matches` | `id`, `session_no`, `order_no`, `class_a_id`, `class_b_id`, `votes_a`, `votes_b`, `winner_id` | PK 对决表；票数变更时调用 `_pk_auto_winner()` 自动更新 `winner_id` |

### 关键 `settings` 键清单

- `competition_title`：比赛标题
- `participant_label`：参赛者称谓（默认 `"班级"`）
- `num_sessions`：场次数量（1–10）
- `session_name_<n>` / `session_type_<n>`：第 `n` 场名称及类型（`"score"` 或 `"pk"`）
- `score_calc_mode`：全局算分方式，`"average"`（直接取平均）或 `"trimmed"`（去最高最低取平均）
- `import_mode`：CSV 导入模式（`"class"` 或 `"person"`）
- `award_tiers`：JSON 数组，形如 `[{"id": "special", "label": "特金奖", "count": 3}, ...]`
- `bg_image` / `bg_image_session_<n>` / `awards_bg_<n>_<tier_id>`：各类大屏背景图相对路径
- `show_judge_avatar`、`font_color`、`judge_name_fs`、`judge_score_fs`、`final_score_fs`、`class_name_fs`：亮分大屏样式参数

---

## 4. 核心业务逻辑索引（`app.py`）

- **算分逻辑**：
  - `SCORE_CALC_MODES`：算分模式元数据（标签、短标题、说明）
  - `get_score_calc_mode()`：读取当前全局算分模式（非法值回退为 `"average"`）
  - `get_dropped_score_indices(nums, mode=None)`：在 `trimmed` 模式且有效分数 $\ge 3$ 时返回 `(max_idx, min_idx)`（保证两个索引不相同，并列极值时只各剔除 1 个）；否则返回 `(None, None)`
  - `trimmed_average(nums, mode=None)`：根据模式计算最终得分；**全站 4 处调用点**为 `display_score`、`results_by_session`、`export_matrix`、`awards_tier`
  - `admin_set_score_mode()`（`POST /admin/set_score_mode`）：成绩汇总页快捷切换入口，带站内路径校验防止开放重定向
- **全局模板注入**：`inject_globals()` 注入 `competition_title`、`session_names`、`session_types`、`available_sessions`、`participant_label`、`score_calc_mode`、`score_calc_info`
- **奖项计算**：`get_award_cfg()` + `compute_award_sets(ranked_pairs, cfg)`（按 `round(score, 2)` 判定同分晋高并压缩下一档名额）
- **大屏渲染**：
  - `templates/display_score.html`：通过 `j.drop_type`（`'high'` / `'low'` / `None`）渲染 `.is-dropped` 样式和 `去掉最高` / `去掉最低` 徽章
  - `templates/results_session.html`：通过 `r.dropped_high_idx` / `r.dropped_low_idx` 标记表格中被剔除的单元格，并在顶部提供实时切换开关
- **CSV 导入**：`_read_csv_rows()` 按 `utf-8-sig` → `gb18030` → `utf-16` 依次尝试解码，兼容 Excel 导出的常见中文编码

---

## 5. 修改与测试约定

1. **禁止污染生产数据**：测试任何路由或数据库变更时，务必通过 `CHORUS_BASE_DIR=<临时目录>` 隔离 SQLite 数据库和上传文件，不要直接改动仓库根目录的 `chorus.db`。
2. **修改算分规则时的同步检查点**：
   - 算分函数：`trimmed_average()` 与 `get_dropped_score_indices()`
   - 展示与导出：`display_score`（含 `display_score.html`）、`results_by_session`（含 `results_session.html`）、`export_matrix`、`awards_tier`
   - 设置表单：`admin_competition_settings`（含 `admin_competition_settings.html`）与 `admin_set_score_mode`
3. **运行快速自检**：
   使用 Flask `test_client()` 配合临时 `CHORUS_BASE_DIR` 验证算分边界（0/1/2/3+ 评委、并列极值、`None` 缺失分）、路由切换与 Excel 导出结果：
   ```bash
   python -c "import os, tempfile; os.environ['CHORUS_BASE_DIR']=tempfile.mkdtemp(); import app; print(app.trimmed_average([60,90,100], mode='trimmed'))"
   ```
4. **Git 提交边界**：
   - `.gitignore` 已排除本地数据库（`chorus.db`）、用户上传文件（`static/uploads/`）、虚拟环境（`.venv/`、`python/`）、打包产物（`build/`、`dist/`、`*.zip`）及 IDE 配置。请勿将现场评委照片或真实比赛数据库提交到远程仓库。
