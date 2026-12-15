# app.py
from flask import Flask, render_template, request, redirect, url_for, session, flash, Response, send_from_directory
import json
import sqlite3
import os
import sys
import re
import time
from PIL import Image, ImageOps
from werkzeug.datastructures import FileStorage

# ── 路径引导：同时支持开发环境和 PyInstaller 打包后的 exe ──────────────
if getattr(sys, 'frozen', False):
    # 打包后：templates/static 在解压临时目录；db/uploads 在 exe 旁边
    _bundle_dir = sys._MEIPASS
    BASE_DIR    = os.environ.get('CHORUS_BASE_DIR', os.path.dirname(sys.executable))
else:
    _bundle_dir = os.environ.get('CHORUS_BUNDLE_DIR',
                                 os.path.dirname(os.path.abspath(__file__)))
    BASE_DIR    = os.environ.get('CHORUS_BASE_DIR', _bundle_dir)

app = Flask(__name__,
            template_folder=os.path.join(_bundle_dir, 'templates'),
            static_folder=os.path.join(_bundle_dir, 'static'))
app.secret_key = "chorus-secret-key"

DB_PATH       = os.path.join(BASE_DIR, "chorus.db")
STATIC_DIR    = os.path.join(BASE_DIR, "static")
UPLOAD_FOLDER = os.path.join(STATIC_DIR, "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# 用户上传文件从 BASE_DIR/static/uploads 提供，打包后也能正确读写
@app.route('/static/uploads/<path:filename>')
def serve_upload(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

DEFAULT_AWARD_TIERS = [
    {"id": "special", "label": "特金奖", "count": 3},
    {"id": "first", "label": "一等奖", "count": 7},
    {"id": "second", "label": "二等奖", "count": 6},
]

_CHINESE_NUMS = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]


def _default_session_name(n):
    if 1 <= n <= len(_CHINESE_NUMS):
        return f"第{_CHINESE_NUMS[n - 1]}场"
    return f"第{n}场"


# ============================ 基础函数 ============================

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    # 评委
    c.execute("""
        CREATE TABLE IF NOT EXISTS judges(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL
        )
    """)
    for col in [
        "ALTER TABLE judges ADD COLUMN avatar TEXT",
        "ALTER TABLE judges ADD COLUMN sessions TEXT",
    ]:
        try:
            c.execute(col)
        except sqlite3.OperationalError:
            pass

    # 班级
    c.execute("""
        CREATE TABLE IF NOT EXISTS classes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            order_no INTEGER DEFAULT 0
        )
    """)
    for col in [
        "ALTER TABLE classes ADD COLUMN session INTEGER DEFAULT 1",
        "ALTER TABLE classes ADD COLUMN program_name TEXT",
    ]:
        try:
            c.execute(col)
        except sqlite3.OperationalError:
            pass
    c.execute("UPDATE classes SET session=1 WHERE session IS NULL")

    # 打分
    c.execute("""
        CREATE TABLE IF NOT EXISTS scores(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            judge_id INTEGER,
            class_id INTEGER,
            total REAL,
            pitch REAL,
            rhythm REAL,
            timbre REAL,
            expression REAL,
            overall REAL,
            original_bonus REAL,
            UNIQUE(judge_id, class_id)
        )
    """)

    # 设置表
    c.execute("""
        CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    defaults = {
        "bg_image": "uploads/bg_default.jpg",
        "show_judge_avatar": "1",
        "font_color": "#FFFFFF",
        "judge_name_fs": "1.0",
        "judge_score_fs": "1.4",
        "final_score_fs": "5.0",
        "class_name_fs": "2.0",
        # 比赛基本信息
        "competition_title": "比赛评分系统",
        "num_sessions": "2",
        "participant_label": "班级",
        "score_calc_mode": "average",
    }
    for k, v in defaults.items():
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (k, v))

    # 奖项设置默认值
    c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('award_label_second','二等奖')")
    c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('award_label_first','一等奖')")
    c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('award_label_special','特金奖')")
    c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('award_count_second','6')")
    c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('award_count_first','7')")
    c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('award_count_special','3')")
    c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
              ("award_tiers", json.dumps(DEFAULT_AWARD_TIERS, ensure_ascii=False)))

    # PK 对决表
    c.execute("""
        CREATE TABLE IF NOT EXISTS pk_matches(
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            session_no INTEGER NOT NULL,
            order_no   INTEGER DEFAULT 0,
            class_a_id INTEGER NOT NULL,
            class_b_id INTEGER NOT NULL,
            votes_a    INTEGER DEFAULT 0,
            votes_b    INTEGER DEFAULT 0,
            winner_id  INTEGER DEFAULT NULL
        )
    """)

    # 读取当前场次数，为每场初始化 settings
    num_sess_row = c.execute("SELECT value FROM settings WHERE key='num_sessions'").fetchone()
    try:
        num_sess = max(1, int(num_sess_row["value"] or "2")) if num_sess_row else 2
    except (TypeError, ValueError):
        num_sess = 2

    for i in range(1, num_sess + 1):
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                  (f"session_name_{i}", _default_session_name(i)))
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                  (f"session_type_{i}", "score"))
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, NULL)",
                  (f"bg_image_session_{i}",))
        for tier_cfg in DEFAULT_AWARD_TIERS:
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, NULL)",
                      (f"awards_bg_{i}_{tier_cfg['id']}",))

    # 迁移 sessions 字段：仅修复旧数据中尚未设置 sessions 的评委
    all_j = c.execute("SELECT id, sessions FROM judges ORDER BY id").fetchall()
    for idx, j in enumerate(all_j, start=1):
        if j["sessions"] is None:
            if idx <= 4:
                sess = "1,2"
            elif idx <= 7:
                sess = "1"
            else:
                sess = "2"
            c.execute("UPDATE judges SET sessions=? WHERE id=?", (sess, j["id"]))

    conn.commit()
    conn.close()


init_db()


def get_setting(key, default=None):
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if row:
        val = row["value"]
        conn.close()
        return val
    if default is not None:
        conn.execute("INSERT INTO settings(key, value) VALUES(?, ?)", (key, default))
        conn.commit()
        conn.close()
        return default
    conn.close()
    return None


def set_setting(key, value):
    conn = get_db()
    conn.execute("""
        INSERT INTO settings(key, value) VALUES(?, ?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
    """, (key, value))
    conn.commit()
    conn.close()


def get_num_sessions():
    try:
        return max(1, int(get_setting("num_sessions", "2") or "2"))
    except (TypeError, ValueError):
        return 2


def get_available_sessions():
    return list(range(1, get_num_sessions() + 1))


def ensure_session_settings(num_sess):
    """确保 1..num_sess 场次的 settings 条目存在（幂等，INSERT OR IGNORE）"""
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE key='award_tiers'").fetchone()
    if row and row["value"]:
        try:
            tier_ids = [t["id"] for t in _normalize_award_tiers(json.loads(row["value"]))]
        except Exception:
            tier_ids = [t["id"] for t in DEFAULT_AWARD_TIERS]
    else:
        tier_ids = [t["id"] for t in DEFAULT_AWARD_TIERS]

    for i in range(1, num_sess + 1):
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                     (f"session_name_{i}", _default_session_name(i)))
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                     (f"session_type_{i}", "score"))
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, NULL)",
                     (f"bg_image_session_{i}",))
        for tid in tier_ids:
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, NULL)",
                         (f"awards_bg_{i}_{tid}",))
    conn.commit()
    conn.close()


def parse_sessions(sessions_str):
    """解析评委参与场次字段，如 '1,2' → {1, 2}"""
    if not sessions_str:
        return set()
    return {int(s.strip()) for s in sessions_str.split(',') if s.strip().isdigit()}


def get_bg_url(session_no=None):
    if session_no is not None and session_no in get_available_sessions():
        rel = get_setting(f"bg_image_session_{session_no}")
        if rel:
            return "/static/" + rel
    rel = get_setting("bg_image", "uploads/bg_default.jpg")
    return "/static/" + rel


def get_awards_bg(session_no: int, tier: str):
    rel = get_setting(f"awards_bg_{session_no}_{tier}")
    if rel:
        return "/static/" + rel
    return get_bg_url()


def get_display_settings():
    return {
        "show_judge_avatar": get_setting("show_judge_avatar", "1"),
        "font_color": get_setting("font_color", "#FFFFFF"),
        "judge_name_fs": float(get_setting("judge_name_fs", "1.0")),
        "judge_score_fs": float(get_setting("judge_score_fs", "1.4")),
        "final_score_fs": float(get_setting("final_score_fs", "5.0")),
        "class_name_fs": float(get_setting("class_name_fs", "2.0")),
    }


def resolve_avatar_path(avatar):
    if not avatar:
        return None
    avatar = avatar.strip()
    if avatar.startswith("http://") or avatar.startswith("https://"):
        return avatar
    if avatar.startswith("/"):
        return avatar
    return "/static/uploads/" + avatar


def save_uploaded_file(file_storage: FileStorage, prefix: str):
    if not file_storage or not file_storage.filename:
        return None
    ext = os.path.splitext(file_storage.filename)[1].lower()
    filename = f"{prefix}_{int(time.time())}{ext}"
    file_storage.save(os.path.join(UPLOAD_FOLDER, filename))
    return filename


def save_cropped_avatar(file_storage: FileStorage, prefix: str = "judge", size=(480, 480)):
    if not file_storage or not file_storage.filename:
        return None
    filename = f"{prefix}_{int(time.time() * 1000)}.jpg"
    target = os.path.join(UPLOAD_FOLDER, filename)
    try:
        with Image.open(file_storage.stream) as img:
            fitted = ImageOps.fit(img.convert("RGB"), size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            fitted.save(target, format="JPEG", quality=92)
    finally:
        file_storage.stream.seek(0)
    return filename


def crop_avatar_file_in_uploads(filename: str, size=(480, 480)):
    if not filename:
        return filename
    if filename.startswith("http://") or filename.startswith("https://") or filename.startswith("/"):
        return filename
    safe_name = os.path.basename(filename.strip())
    src = os.path.join(UPLOAD_FOLDER, safe_name)
    if not os.path.isfile(src):
        return filename
    out_name = f"judge_{int(time.time() * 1000)}.jpg"
    out_path = os.path.join(UPLOAD_FOLDER, out_name)
    with Image.open(src) as img:
        fitted = ImageOps.fit(img.convert("RGB"), size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        fitted.save(out_path, format="JPEG", quality=92)
    return out_name


SCORE_CALC_MODES = {
    "average": {
        "label": "直接取平均",
        "short_label": "平均分（全部评委）",
        "desc": "所有有效评委评分直接取平均",
    },
    "trimmed": {
        "label": "去最高最低取平均",
        "short_label": "平均分（去最高最低）",
        "desc": "去掉一个最高分和一个最低分后取平均（不足 3 人时自动取全部平均）",
    },
}


def get_score_calc_mode():
    mode = get_setting("score_calc_mode", "average")
    return mode if mode in SCORE_CALC_MODES else "average"


def get_dropped_score_indices(nums, mode=None):
    """返回被剔除的最高分和最低分索引 (max_idx, min_idx)；不剔除时返回 (None, None)。"""
    if mode is None:
        mode = get_score_calc_mode()
    if mode != "trimmed":
        return None, None
    indexed = [(idx, float(x)) for idx, x in enumerate(nums) if x is not None]
    if len(indexed) < 3:
        return None, None
    max_idx = max(indexed, key=lambda item: item[1])[0]
    min_idx = min((item for item in indexed if item[0] != max_idx), key=lambda item: item[1])[0]
    return max_idx, min_idx


def trimmed_average(nums, mode=None):
    vals = [float(x) for x in nums if x is not None]
    if not vals:
        return 0.0
    if mode is None:
        mode = get_score_calc_mode()
    if mode == "trimmed" and len(vals) >= 3:
        sorted_vals = sorted(vals)
        trimmed = sorted_vals[1:-1]
        return sum(trimmed) / len(trimmed)
    return sum(vals) / len(vals)


# ============================ 全局模板变量 ============================

@app.context_processor
def inject_globals():
    available = get_available_sessions()
    session_names = {i: get_setting(f'session_name_{i}', _default_session_name(i)) for i in available}
    session_types = {i: get_setting(f'session_type_{i}', 'score') for i in available}
    score_calc_mode = get_score_calc_mode()
    return {
        'competition_title': get_setting('competition_title', '比赛评分系统'),
        'session_names': session_names,
        'session_types': session_types,
        'available_sessions': available,
        'participant_label': get_setting('participant_label', '班级'),
        'score_calc_mode': score_calc_mode,
        'score_calc_info': SCORE_CALC_MODES[score_calc_mode],
    }


# ============================ 奖项自定义 & 同分晋高 ============================

def _sanitize_award_id(value):
    text = re.sub(r"[^a-z0-9_]+", "_", (value or "").strip().lower())
    return text.strip("_")


def _normalize_award_tiers(raw_tiers):
    tiers = []
    used_ids = set()
    for idx, item in enumerate(raw_tiers, start=1):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip()
        if not label:
            continue
        try:
            count = max(0, int(item.get("count", 0)))
        except (TypeError, ValueError):
            count = 0
        tier_id = _sanitize_award_id(item.get("id"))
        if not tier_id or tier_id in used_ids:
            base = f"tier_{idx}"
            tier_id = base
            seq = 2
            while tier_id in used_ids:
                tier_id = f"{base}_{seq}"
                seq += 1
        used_ids.add(tier_id)
        tiers.append({"id": tier_id, "label": label, "count": count})
    return tiers


def get_award_cfg():
    raw = get_setting("award_tiers")
    tiers = []
    if raw:
        try:
            tiers = _normalize_award_tiers(json.loads(raw))
        except (TypeError, ValueError, json.JSONDecodeError):
            tiers = []
    if not tiers:
        tiers = _normalize_award_tiers([
            {
                "id": item["id"],
                "label": get_setting(f"award_label_{item['id']}", item["label"]),
                "count": get_setting(f"award_count_{item['id']}", str(item["count"])),
            }
            for item in DEFAULT_AWARD_TIERS
        ])
        set_setting("award_tiers", json.dumps(tiers, ensure_ascii=False))
    labels = {item["id"]: item["label"] for item in tiers}
    counts = {item["id"]: item["count"] for item in tiers}
    ranking = [item["id"] for item in tiers]
    navigation = list(reversed(ranking))
    return {
        "tiers": tiers,
        "labels": labels,
        "counts": counts,
        "ranking": ranking,
        "navigation": navigation,
    }


def compute_award_sets(ranked_pairs, cfg):
    def norm(x):
        return None if x is None else round(float(x), 2)

    n = len(ranked_pairs)
    if n == 0:
        return {tier["id"]: set() for tier in cfg["tiers"]}

    normed = [(cid, norm(sc)) for cid, sc in ranked_pairs]
    remain = {tier["id"]: cfg["counts"].get(tier["id"], 0) for tier in cfg["tiers"]}
    winners = {tier["id"]: [] for tier in cfg["tiers"]}
    i = 0

    for idx, tier in enumerate(cfg["ranking"]):
        want = remain[tier]
        if i >= n or want <= 0:
            continue
        end = min(i + want - 1, n - 1)
        cutoff = normed[end][1]
        j = end + 1
        while j < n and normed[j][1] == cutoff:
            j += 1
        winners[tier] = [normed[k][0] for k in range(i, j)]
        extra = max(0, j - (i + want))
        if extra > 0 and idx + 1 < len(cfg["ranking"]):
            next_tier = cfg["ranking"][idx + 1]
            remain[next_tier] = max(0, remain[next_tier] - extra)
        i = j
        if i >= n:
            break

    return {k: set(v) for k, v in winners.items()}


# ============================ 路由：公共 ============================

@app.route("/")
def index():
    return render_template("home.html")


@app.route("/admin")
def admin_home():
    return render_template("admin_home.html")


# ============================ 路由：评委端 ============================

@app.route("/judge/select", methods=["GET", "POST"])
def judge_select():
    conn = get_db()
    rows = conn.execute("SELECT * FROM judges ORDER BY id").fetchall()
    conn.close()

    judges = [{
        "id": r["id"],
        "name": r["name"],
        "avatar_url": resolve_avatar_path(r["avatar"]),
    } for r in rows]

    if request.method == "POST":
        judge_id = request.form.get("judge_id")
        if not judge_id:
            flash("请选择评委姓名")
            return redirect(url_for("judge_select"))
        session["judge_id"] = int(judge_id)
        return redirect(url_for("judge_select_session"))

    return render_template("judge_select.html", judges=judges)


@app.route("/judge/session", methods=["GET", "POST"])
def judge_select_session():
    if "judge_id" not in session:
        return redirect(url_for("judge_select"))

    if request.method == "POST":
        sess_no = request.form.get("session_no")
        try:
            sess_int = int(sess_no)
        except (TypeError, ValueError):
            sess_int = 0
        if sess_int not in get_available_sessions():
            flash("请选择有效的场次")
            return redirect(url_for("judge_select_session"))
        # 校验该评委是否被分配到此场次
        conn = get_db()
        judge_row = conn.execute("SELECT sessions FROM judges WHERE id=?",
                                 (session.get("judge_id"),)).fetchone()
        conn.close()
        if not judge_row or sess_int not in parse_sessions(judge_row["sessions"]):
            flash("您未被分配到该场次，无法进入")
            return redirect(url_for("judge_select_session"))
        session["active_session"] = sess_int
        return redirect(url_for("judge_classes"))

    return render_template("judge_select_session.html")


@app.route("/judge/classes")
def judge_classes():
    judge_id = session.get("judge_id")
    active_session = session.get("active_session")
    if not judge_id:
        return redirect(url_for("judge_select"))
    if not active_session:
        return redirect(url_for("judge_select_session"))

    if get_setting(f"session_type_{active_session}", "score") == "pk":
        return redirect(url_for("judge_pk_list"))

    conn = get_db()
    classes = conn.execute("""
        SELECT c.id, c.name, c.order_no, c.session, c.program_name,
               (SELECT total FROM scores s
                WHERE s.judge_id=? AND s.class_id=c.id) AS my_score
        FROM classes c
        WHERE c.session=?
        ORDER BY c.order_no, c.id
    """, (judge_id, active_session)).fetchall()
    conn.close()

    return render_template("judge_classes.html",
                           classes=classes,
                           active_session=active_session)


@app.route("/judge/score/<int:class_id>", methods=["GET", "POST"])
def judge_score(class_id):
    judge_id = session.get("judge_id")
    active_session = session.get("active_session")
    if not judge_id:
        return redirect(url_for("judge_select"))
    if not active_session:
        return redirect(url_for("judge_select_session"))

    conn = get_db()
    class_row = conn.execute("SELECT * FROM classes WHERE id=?", (class_id,)).fetchone()
    if not class_row:
        conn.close()
        return "参赛对象不存在", 404
    if class_row["session"] != active_session:
        conn.close()
        flash("该参赛对象不属于当前场次，请返回列表重新选择。")
        return redirect(url_for("judge_classes"))

    # 检查评委是否参与本场
    judge_row = conn.execute("SELECT sessions FROM judges WHERE id=?", (judge_id,)).fetchone()
    if judge_row and active_session not in parse_sessions(judge_row["sessions"]):
        conn.close()
        flash("您在本场不参与评分。")
        return redirect(url_for("judge_classes"))

    score_row = conn.execute("""
        SELECT * FROM scores WHERE judge_id=? AND class_id=?
    """, (judge_id, class_id)).fetchone()

    if request.method == "POST":
        def f(name):
            val = request.form.get(name)
            return float(val) if val else 0.0

        pitch = f("pitch")
        rhythm = f("rhythm")
        timbre = f("timbre")
        expression = f("expression")
        overall = f("overall")
        original_bonus = f("original_bonus")

        total_override = request.form.get("total_override")
        if total_override:
            total = float(total_override)
        else:
            total = pitch + rhythm + timbre + expression + overall + original_bonus

        if total < 0 or total > 100:
            flash("总分不合理，请检查输入（0~100）")
            conn.close()
            return redirect(request.url)

        conn.execute("""
            INSERT INTO scores(judge_id, class_id, total, pitch, rhythm, timbre,
                               expression, overall, original_bonus)
            VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(judge_id, class_id) DO UPDATE SET
                total=excluded.total,
                pitch=excluded.pitch,
                rhythm=excluded.rhythm,
                timbre=excluded.timbre,
                expression=excluded.expression,
                overall=excluded.overall,
                original_bonus=excluded.original_bonus
        """, (judge_id, class_id, total, pitch, rhythm, timbre,
              expression, overall, original_bonus))
        conn.commit()
        conn.close()
        flash("评分已提交")
        return redirect(url_for("judge_classes"))

    conn.close()
    return render_template("judge_score.html",
                           class_row=class_row,
                           score_row=score_row,
                           active_session=active_session)


# ============================ 路由：展示端 ============================

@app.route("/display/<int:class_id>", methods=["GET"], endpoint="display_score")
def display_score(class_id):
    conn = get_db()
    class_row = conn.execute("SELECT * FROM classes WHERE id=?", (class_id,)).fetchone()
    if not class_row:
        conn.close()
        return "参赛对象不存在", 404

    rows = conn.execute("""
        SELECT j.id AS judge_id, j.name AS judge_name, j.avatar AS avatar,
               j.sessions AS sessions, s.total
        FROM scores s
        JOIN judges j ON j.id=s.judge_id
        WHERE s.class_id=?
        ORDER BY j.id
    """, (class_id,)).fetchall()
    conn.close()

    judge_scores = []
    for r in rows:
        if class_row["session"] not in parse_sessions(r["sessions"]):
            continue
        judge_scores.append({
            "name": r["judge_name"],
            "avatar_url": resolve_avatar_path(r["avatar"]),
            "total": r["total"],
            "drop_type": None,
        })

    score_mode = get_score_calc_mode()
    totals = [r["total"] for r in judge_scores]
    max_idx, min_idx = get_dropped_score_indices(totals, mode=score_mode)
    if max_idx is not None:
        judge_scores[max_idx]["drop_type"] = "high"
    if min_idx is not None:
        judge_scores[min_idx]["drop_type"] = "low"

    final_score = trimmed_average(totals, mode=score_mode)
    final_score_str = f"{final_score:.2f}"
    bg_url = get_bg_url(class_row["session"])
    display_cfg = get_display_settings()

    conn2 = get_db()
    prev_row = conn2.execute("""
        SELECT id FROM classes
        WHERE session=? AND order_no<?
        ORDER BY order_no DESC, id DESC
        LIMIT 1
    """, (class_row["session"], class_row["order_no"])).fetchone()
    next_row = conn2.execute("""
        SELECT id FROM classes
        WHERE session=? AND order_no>?
        ORDER BY order_no ASC, id ASC
        LIMIT 1
    """, (class_row["session"], class_row["order_no"])).fetchone()
    conn2.close()
    prev_id = prev_row["id"] if prev_row else None
    next_id = next_row["id"] if next_row else None

    return render_template("display_score.html",
                           class_row=class_row,
                           judge_scores=judge_scores,
                           final_score_str=final_score_str,
                           bg_url=bg_url,
                           display_cfg=display_cfg,
                           prev_id=prev_id,
                           next_id=next_id)


# ============================ 路由：后台 ============================

@app.route("/admin/competition_settings", methods=["GET", "POST"])
def admin_competition_settings():
    """比赛基本信息设置：标题、场次名称、参赛者标签"""
    if request.method == "POST":
        # 先处理场次数量
        try:
            new_num = max(1, min(10, int(request.form.get("num_sessions", "2") or "2")))
        except (TypeError, ValueError):
            new_num = get_num_sessions()
        old_num = get_num_sessions()
        set_setting("num_sessions", str(new_num))
        if new_num > old_num:
            ensure_session_settings(new_num)

        for key in ["competition_title", "participant_label"]:
            val = request.form.get(key, "").strip()
            if val:
                set_setting(key, val)
        for i in range(1, new_num + 1):
            val = request.form.get(f"session_name_{i}", "").strip()
            if val:
                set_setting(f"session_name_{i}", val)
            stype = request.form.get(f"session_type_{i}", "score")
            if stype in ("score", "pk"):
                set_setting(f"session_type_{i}", stype)
        import_mode = request.form.get("import_mode", "class")
        if import_mode in ("class", "person"):
            set_setting("import_mode", import_mode)
        score_calc_mode = request.form.get("score_calc_mode", "average")
        if score_calc_mode in SCORE_CALC_MODES:
            set_setting("score_calc_mode", score_calc_mode)
        ids = request.form.getlist("award_id")
        labels = request.form.getlist("award_label")
        counts = request.form.getlist("award_count")
        tiers_raw = []
        used_ids = set()
        for idx, label in enumerate(labels):
            label = label.strip()
            if not label:
                continue
            source_id = ids[idx].strip() if idx < len(ids) else ""
            tier_id = _sanitize_award_id(source_id)
            if not tier_id or tier_id in used_ids:
                base = f"tier_{len(used_ids) + 1}"
                tier_id = base
                seq = 2
                while tier_id in used_ids:
                    tier_id = f"{base}_{seq}"
                    seq += 1
            used_ids.add(tier_id)
            count_raw = counts[idx].strip() if idx < len(counts) else "0"
            try:
                count = max(0, int(count_raw or "0"))
            except ValueError:
                count = 0
            tiers_raw.append({"id": tier_id, "label": label, "count": count})
        tiers = _normalize_award_tiers(tiers_raw)
        if not tiers:
            flash("至少保留一个奖项")
            return redirect(url_for("admin_competition_settings"))
        set_setting("award_tiers", json.dumps(tiers, ensure_ascii=False))
        flash("比赛设置已保存")
        return redirect(url_for("admin_competition_settings"))

    award_cfg = get_award_cfg()
    num_sess = get_num_sessions()
    available = list(range(1, num_sess + 1))
    cfg = {
        "competition_title": get_setting("competition_title", "比赛评分系统"),
        "num_sessions": num_sess,
        "session_names": {i: get_setting(f"session_name_{i}", _default_session_name(i)) for i in available},
        "session_types": {i: get_setting(f"session_type_{i}", "score") for i in available},
        "participant_label": get_setting("participant_label", "班级"),
        "import_mode": get_setting("import_mode", "class"),
        "score_calc_mode": get_score_calc_mode(),
        "award_tiers": award_cfg["tiers"],
        "award_labels": award_cfg["labels"],
        "award_counts": award_cfg["counts"],
    }
    return render_template("admin_competition_settings.html", cfg=cfg)


@app.route("/admin/set_score_mode", methods=["POST"])
def admin_set_score_mode():
    mode = request.form.get("score_calc_mode", "").strip()
    if mode in SCORE_CALC_MODES:
        set_setting("score_calc_mode", mode)
        flash(f"已切换算分方式：{SCORE_CALC_MODES[mode]['label']}")
    else:
        flash("无效的算分方式")
    next_url = (request.form.get("next") or "").strip()
    if next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(url_for("results"))


@app.route("/admin/upload_bg", methods=["GET", "POST"])
def upload_bg():
    available = get_available_sessions()
    if request.method == "POST":
        target = request.form.get("target", "global")
        file = request.files.get("bg_image")
        if not file or not file.filename:
            flash("请先选择图片文件")
            return redirect(request.url)

        filename = save_uploaded_file(file, f"bg_{target}")
        if target.startswith("session_"):
            try:
                sess_n = int(target.split("_", 1)[1])
            except (ValueError, IndexError):
                sess_n = 0
            if sess_n in available:
                set_setting(f"bg_image_session_{sess_n}", f"uploads/{filename}")
                flash(f"已更新：第 {sess_n} 场背景")
            else:
                set_setting("bg_image", f"uploads/{filename}")
                flash("已更新：通用背景")
        else:
            set_setting("bg_image", f"uploads/{filename}")
            flash("已更新：通用背景")
        return redirect(url_for("upload_bg"))

    preview = {"global": get_bg_url(None)}
    for s in available:
        preview[f"session_{s}"] = get_bg_url(s)
    return render_template("upload_bg.html", preview=preview, available_sessions=available)


@app.route("/admin/awards_bg", methods=["GET", "POST"], endpoint="admin_awards_bg")
def admin_awards_bg():
    award_cfg = get_award_cfg()
    tier_ids = {item["id"] for item in award_cfg["tiers"]}
    available = get_available_sessions()
    current = {}
    for sess in available:
        for tier in tier_ids:
            key = f"awards_bg_{sess}_{tier}"
            val = get_setting(key)
            current[(sess, tier)] = ("/static/" + val) if val else None

    if request.method == "POST":
        session_no = request.form.get("session_no")
        tier = request.form.get("tier")
        file = request.files.get("awards_bg")
        valid_sess = {str(s) for s in available}
        if session_no not in valid_sess or tier not in tier_ids:
            flash("参数无效")
            return redirect(url_for("admin_awards_bg"))
        if not file or not file.filename:
            flash("请先选择图片文件")
            return redirect(url_for("admin_awards_bg"))

        filename = save_uploaded_file(file, f"awards_{session_no}_{tier}")
        set_setting(f"awards_bg_{session_no}_{tier}", f"uploads/{filename}")
        flash(f"已更新：第{session_no}场《{award_cfg['labels'][tier]}》背景")
        return redirect(url_for("admin_awards_bg"))

    return render_template("admin_awards_bg.html",
                           current=current,
                           award_tiers=award_cfg["tiers"],
                           award_labels=award_cfg["labels"],
                           available_sessions=available)


@app.route("/admin/results", methods=["GET"], endpoint="results")
def results_redirect():
    return redirect(url_for("results_by_session", session_no=1))


@app.route("/admin/results/<int:session_no>", methods=["GET"], endpoint="results_by_session")
def results_by_session(session_no):
    if session_no not in get_available_sessions():
        return "无效场次", 404

    conn = get_db()

    all_judges = conn.execute("SELECT id, name, sessions FROM judges ORDER BY id").fetchall()
    judges = [j for j in all_judges if session_no in parse_sessions(j["sessions"])]

    classes = conn.execute("""
        SELECT id, name, order_no
        FROM classes
        WHERE session=?
        ORDER BY order_no, id
    """, (session_no,)).fetchall()

    sc_rows = conn.execute("""
        SELECT s.class_id, s.judge_id, s.total
        FROM scores s
        JOIN classes c ON c.id = s.class_id
        WHERE c.session=?
    """, (session_no,)).fetchall()
    conn.close()

    scores_map = {c["id"]: {} for c in classes}
    for r in sc_rows:
        if r["class_id"] in scores_map:
            scores_map[r["class_id"]][r["judge_id"]] = r["total"]

    score_mode = get_score_calc_mode()
    class_avg = {}
    class_dropped = {}
    for c in classes:
        row_scores = [scores_map[c["id"]].get(j["id"]) for j in judges]
        totals = [v for v in row_scores if v is not None]
        avg = trimmed_average(totals, mode=score_mode) if totals else None
        class_avg[c["id"]] = avg
        class_dropped[c["id"]] = get_dropped_score_indices(row_scores, mode=score_mode)

    cfg = get_award_cfg()
    ranked = [(c["id"], class_avg[c["id"]]) for c in classes if class_avg[c["id"]] is not None]
    ranked.sort(key=lambda x: x[1], reverse=True)
    award_sets = compute_award_sets(ranked, cfg)

    def award_of(cid):
        for tier in cfg["ranking"]:
            if cid in award_sets[tier]:
                return cfg["labels"][tier]
        return "—"

    matrix_rows = []
    for c in classes:
        high_idx, low_idx = class_dropped[c["id"]]
        row = {
            "id": c["id"],
            "name": c["name"],
            "order_no": c["order_no"],
            "scores": [scores_map[c["id"]].get(j["id"]) for j in judges],
            "dropped_high_idx": high_idx,
            "dropped_low_idx": low_idx,
            "avg": class_avg[c["id"]],
            "award": award_of(c["id"])
        }
        matrix_rows.append(row)

    return render_template("results_session.html",
                           active_session=session_no,
                           judges=judges,
                           rows=matrix_rows)


@app.route("/admin/export_matrix/<int:session_no>", methods=["GET"], endpoint="export_matrix")
def export_matrix(session_no):
    if session_no not in get_available_sessions():
        return "无效场次", 404

    import io
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side, numbers
    from openpyxl.utils import get_column_letter

    conn = get_db()
    all_judges = conn.execute("SELECT id, name, sessions FROM judges ORDER BY id").fetchall()
    judges = [j for j in all_judges if session_no in parse_sessions(j["sessions"])]

    classes = conn.execute("""
        SELECT id, name, order_no, program_name
        FROM classes
        WHERE session=?
        ORDER BY order_no, id
    """, (session_no,)).fetchall()
    sc_rows = conn.execute("""
        SELECT s.class_id, s.judge_id, s.total
        FROM scores s
        JOIN classes c ON c.id = s.class_id
        WHERE c.session=?
    """, (session_no,)).fetchall()
    conn.close()

    scores_map = {c["id"]: {} for c in classes}
    for r in sc_rows:
        if r["class_id"] in scores_map:
            scores_map[r["class_id"]][r["judge_id"]] = r["total"]

    score_mode = get_score_calc_mode()
    class_avg = {}
    for c in classes:
        totals = [scores_map[c["id"]].get(j["id"]) for j in judges
                  if scores_map[c["id"]].get(j["id"]) is not None]
        class_avg[c["id"]] = trimmed_average(totals, mode=score_mode) if totals else None

    cfg = get_award_cfg()
    ranked = [(c["id"], class_avg[c["id"]]) for c in classes if class_avg[c["id"]] is not None]
    ranked.sort(key=lambda x: x[1], reverse=True)
    award_sets = compute_award_sets(ranked, cfg)

    def award_of(cid):
        for tier in cfg["ranking"]:
            if cid in award_sets[tier]:
                return cfg["labels"][tier]
        return "—"

    participant_label = get_setting("participant_label", "班级")
    has_program = any(c["program_name"] for c in classes)
    session_name = get_setting(f"session_name_{session_no}", f"第{session_no}场")

    # ── 构建 Excel ────────────────────────────────────────────────────
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = session_name

    # 样式定义
    _thin = Side(style="thin", color="D1D5DB")
    _border = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
    _center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    _left   = Alignment(horizontal="left",   vertical="center", wrap_text=True)

    def _hdr_cell(cell, value, bg="1E3A5F"):
        cell.value = value
        cell.font  = Font(name="微软雅黑", bold=True, color="FFFFFF", size=11)
        cell.fill  = PatternFill("solid", fgColor=bg)
        cell.alignment = _center
        cell.border = _border

    def _data_cell(cell, value, align=_center, bold=False, color=None, num_fmt=None):
        cell.value = value
        cell.font  = Font(name="微软雅黑", bold=bold,
                          color=color if color else "1F2937", size=10)
        cell.alignment = align
        cell.border = _border
        if num_fmt:
            cell.number_format = num_fmt

    # ── 表头行 ─────────────────────────────────────────────────────────
    headers = ["出场顺序", participant_label]
    if has_program:
        headers.append("节目名称")
    headers += [j["name"] for j in judges]
    headers += [SCORE_CALC_MODES[score_mode]["short_label"], "奖项"]

    for col_idx, h in enumerate(headers, 1):
        _hdr_cell(ws.cell(row=1, column=col_idx), h)

    # ── 数据行 ─────────────────────────────────────────────────────────
    for row_idx, c in enumerate(classes, 2):
        # 斑马纹
        row_bg = "F8FAFC" if row_idx % 2 == 0 else "FFFFFF"

        col = 1
        _data_cell(ws.cell(row=row_idx, column=col), c["order_no"])
        col += 1

        _data_cell(ws.cell(row=row_idx, column=col), c["name"],
                   align=_left, bold=True)
        col += 1

        if has_program:
            _data_cell(ws.cell(row=row_idx, column=col),
                       c["program_name"] or "", align=_left)
            col += 1

        # 各评委分
        for j in judges:
            v = scores_map[c["id"]].get(j["id"])
            cell = ws.cell(row=row_idx, column=col)
            if v is not None:
                _data_cell(cell, round(float(v), 2), num_fmt="0.00")
            else:
                _data_cell(cell, "—")
            col += 1

        # 平均分
        avg = class_avg[c["id"]]
        cell = ws.cell(row=row_idx, column=col)
        if avg is not None:
            _data_cell(cell, round(avg, 2), bold=True, color="1D4ED8", num_fmt="0.00")
        else:
            _data_cell(cell, "—")
        col += 1

        # 奖项
        award = award_of(c["id"])
        cell = ws.cell(row=row_idx, column=col)
        award_color = {"特金奖": "B45309", "一等奖": "1D4ED8",
                       "二等奖": "065F46"}.get(award, "6B7280")
        _data_cell(cell, award, bold=(award != "—"), color=award_color)

    # ── 列宽自适应 ─────────────────────────────────────────────────────
    col_widths = [8, 16]
    if has_program:
        col_widths.append(18)
    col_widths += [10] * len(judges)
    col_widths += [20, 10]

    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # 冻结首行
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 32

    # ── 输出 ───────────────────────────────────────────────────────────
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    from urllib.parse import quote
    filename = f"results_{session_name}.xlsx"
    encoded = quote(filename, safe='')
    return Response(
        buf.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=\"results.xlsx\"; filename*=UTF-8''{encoded}"}
    )


@app.route("/admin/export_scores", methods=["GET"], endpoint="export_scores")
def export_scores():
    conn = get_db()
    rows = conn.execute("""
        SELECT c.session,
               c.order_no,
               c.name       AS class_name,
               c.program_name,
               j.name       AS judge_name,
               s.total, s.pitch, s.rhythm, s.timbre, s.expression, s.overall, s.original_bonus
        FROM scores s
        JOIN classes c ON c.id = s.class_id
        JOIN judges  j ON j.id = s.judge_id
        ORDER BY c.session, c.order_no, c.id, j.id
    """).fetchall()
    conn.close()

    participant_label = get_setting("participant_label", "班级")
    header = ["场次", "出场顺序", participant_label, "节目名称", "评委",
              "总分", "音准", "节奏", "音色", "歌曲表达", "综合印象", "原创附加分"]
    lines = [",".join(header)]
    for r in rows:
        def fmt(v): return "" if v is None else str(v)
        lines.append(",".join([
            fmt(r["session"]), fmt(r["order_no"]), fmt(r["class_name"]),
            fmt(r["program_name"]), fmt(r["judge_name"]),
            fmt(r["total"]), fmt(r["pitch"]), fmt(r["rhythm"]),
            fmt(r["timbre"]), fmt(r["expression"]), fmt(r["overall"]), fmt(r["original_bonus"]),
        ]))

    csv_data = "\n".join(lines)
    return Response(
        csv_data,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment;filename=chorus_scores_detail.csv"}
    )


@app.route("/admin/classes", endpoint="admin_classes")
def admin_classes_redirect():
    return redirect(url_for("admin_classes_by_session", session_no=1))


@app.route("/admin/classes/<int:session_no>", methods=["GET", "POST"])
def admin_classes_by_session(session_no):
    if session_no != 0 and session_no not in get_available_sessions():
        return "无效场次", 404

    conn = get_db()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        order_no = request.form.get("order_no", "").strip()
        program_name = request.form.get("program_name", "").strip()
        if not name:
            flash("名称不能为空")
        else:
            try:
                order_no_int = int(order_no) if order_no else 0
            except ValueError:
                order_no_int = 0
            conn.execute("""
                INSERT INTO classes(name, order_no, session, program_name) VALUES(?,?,?,?)
            """, (name, order_no_int, session_no, program_name))
            conn.commit()
            if session_no == 0:
                flash("已新增到「待分配」")
            else:
                flash(f"已在「{get_setting(f'session_name_{session_no}', f'第{session_no}场')}」新增参赛对象")

    classes = conn.execute("""
        SELECT * FROM classes
        WHERE session=?
        ORDER BY order_no, id
    """, (session_no,)).fetchall()
    conn.close()
    return render_template("admin_classes.html",
                           classes=classes,
                           active_session=session_no)


@app.route("/admin/class/<int:class_id>/edit", methods=["GET", "POST"])
def admin_class_edit(class_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM classes WHERE id=?", (class_id,)).fetchone()
    if not row:
        conn.close()
        return "参赛对象不存在", 404

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        order_no = request.form.get("order_no", "").strip()
        session_no = request.form.get("session", "").strip()
        program_name = request.form.get("program_name", "").strip()
        if not name:
            flash("名称不能为空")
        else:
            try:
                order_no_int = int(order_no) if order_no else 0
            except ValueError:
                order_no_int = 0
            try:
                session_int = int(session_no) if session_no else row["session"]
            except ValueError:
                session_int = row["session"]
            conn.execute("""
                UPDATE classes SET name=?, order_no=?, session=?, program_name=? WHERE id=?
            """, (name, order_no_int, session_int, program_name, class_id))
            conn.commit()
            conn.close()
            flash("信息已更新")
            return redirect(url_for("admin_classes_by_session", session_no=session_int))
    conn.close()
    return render_template("admin_class_edit.html", class_row=row)


@app.route("/admin/class/<int:class_id>/rename", methods=["POST"])
def admin_class_rename(class_id):
    """行内快速改名，仅更新 name 字段"""
    name = request.form.get("name", "").strip()
    if not name:
        flash("名称不能为空")
    else:
        conn = get_db()
        conn.execute("UPDATE classes SET name=? WHERE id=?", (name, class_id))
        conn.commit()
        conn.close()
    # 回到该班所属场次的列表
    conn2 = get_db()
    row = conn2.execute("SELECT session FROM classes WHERE id=?", (class_id,)).fetchone()
    conn2.close()
    sess = row["session"] if row else 1
    return redirect(url_for("admin_classes_by_session", session_no=sess))


@app.route("/admin/class/<int:class_id>/delete", methods=["POST"])
def admin_class_delete(class_id):
    conn = get_db()
    row = conn.execute("SELECT session FROM classes WHERE id=?", (class_id,)).fetchone()
    sess = row["session"] if row else 1
    conn.execute("DELETE FROM scores WHERE class_id=?", (class_id,))
    conn.execute("DELETE FROM classes WHERE id=?", (class_id,))
    conn.commit()
    conn.close()
    flash("参赛对象及其评分已删除")
    return redirect(url_for("admin_classes_by_session", session_no=sess))


@app.route("/admin/classes/<int:session_no>/copy_from", methods=["GET", "POST"])
def admin_classes_copy_from(session_no):
    """GET: 展示来源场次的选手列表供勾选；POST: 按勾选顺序复制到 session_no"""
    if session_no != 0 and session_no not in get_available_sessions():
        return "无效场次", 404

    available = get_available_sessions()
    src_s = (request.args.get("source_session") or request.form.get("source_session") or "").strip()
    try:
        src = int(src_s)
    except ValueError:
        flash("请选择来源场次")
        return redirect(url_for("admin_classes_by_session", session_no=session_no))
    if src not in available and src != 0:
        flash("来源场次无效")
        return redirect(url_for("admin_classes_by_session", session_no=session_no))
    if src == session_no:
        flash("来源与目标场次相同，无需复制")
        return redirect(url_for("admin_classes_by_session", session_no=session_no))

    src_label = get_setting(f"session_name_{src}", f"第{src}场") if src != 0 else "待分配"
    dst_label = get_setting(f"session_name_{session_no}", f"第{session_no}场") if session_no != 0 else "待分配"

    conn = get_db()

    if request.method == "GET":
        src_classes = conn.execute(
            "SELECT id, name, order_no, program_name FROM classes WHERE session=? ORDER BY order_no, id",
            (src,)
        ).fetchall()
        conn.close()
        return render_template("admin_classes_copy_from.html",
                               session_no=session_no,
                               src=src,
                               src_label=src_label,
                               dst_label=dst_label,
                               src_classes=src_classes)

    # POST: class_ids 按勾选顺序排列（由前端 hidden input 传入）
    order_str = request.form.get("selection_order", "")
    checked_ids = request.form.getlist("class_ids")
    checked_set = set(checked_ids)

    # 按 selection_order 排列，过滤掉未勾选的
    if order_str:
        ordered_ids = [cid for cid in order_str.split(",") if cid in checked_set]
    else:
        ordered_ids = checked_ids  # 回退：直接使用表单顺序

    if not ordered_ids:
        conn.close()
        flash("未选择任何选手")
        return redirect(url_for("admin_classes_copy_from", session_no=session_no, source_session=src))

    # 查出选中的选手信息，按 ordered_ids 顺序插入，出场顺序按 1,2,3... 重新编号
    all_rows = {
        str(r["id"]): r for r in conn.execute(
            "SELECT id, name, order_no, program_name FROM classes WHERE session=?", (src,)
        ).fetchall()
    }
    inserted = 0
    for seq, cid in enumerate(ordered_ids, start=1):
        r = all_rows.get(cid)
        if not r:
            continue
        conn.execute(
            "INSERT INTO classes(name, order_no, session, program_name) VALUES(?,?,?,?)",
            (r["name"], seq, session_no, r["program_name"])
        )
        inserted += 1
    conn.commit()
    conn.close()
    flash(f"已将 {inserted} 名选手从「{src_label}」复制到「{dst_label}」")
    return redirect(url_for("admin_classes_by_session", session_no=session_no))


@app.route("/admin/class/<int:class_id>/assign_session", methods=["POST"])
def admin_class_assign_session(class_id):
    """将选手快速分配（或移动）到指定场次"""
    target_s = request.form.get("target_session", "").strip()
    try:
        target = int(target_s)
    except ValueError:
        flash("请选择有效场次")
        return redirect(url_for("admin_classes_by_session", session_no=0))
    if target != 0 and target not in get_available_sessions():
        flash("无效场次")
        return redirect(url_for("admin_classes_by_session", session_no=0))

    conn = get_db()
    row = conn.execute("SELECT session FROM classes WHERE id=?", (class_id,)).fetchone()
    from_sess = row["session"] if row else 0
    conn.execute("UPDATE classes SET session=? WHERE id=?", (target, class_id))
    conn.commit()
    conn.close()

    if target == 0:
        label = "待分配"
    else:
        label = get_setting(f"session_name_{target}", f"第{target}场")
    flash(f"已移至「{label}」")
    return redirect(url_for("admin_classes_by_session", session_no=from_sess))


@app.route("/admin/judges", methods=["GET", "POST"])
def admin_judges():
    conn = get_db()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        avatar_text = request.form.get("avatar", "").strip()
        avatar_file = request.files.get("avatar_file")
        sessions_list = request.form.getlist("sessions")
        if not name:
            flash("评委姓名不能为空")
        else:
            avatar_value = None
            if avatar_file and avatar_file.filename:
                avatar_value = save_cropped_avatar(avatar_file, "judge")
            elif avatar_text:
                avatar_value = crop_avatar_file_in_uploads(avatar_text)
            valid_sess = {str(s) for s in get_available_sessions()}
            sessions_str = ",".join(s for s in sessions_list if s in valid_sess)
            if not sessions_str:
                sessions_str = ",".join(str(s) for s in get_available_sessions())
            conn.execute("INSERT INTO judges(name, avatar, sessions) VALUES(?, ?, ?)",
                         (name, avatar_value, sessions_str))
            conn.commit()
            flash("评委已新增")

    rows = conn.execute("SELECT * FROM judges ORDER BY id").fetchall()
    judges = []
    for r in rows:
        judges.append({
            "id": r["id"],
            "name": r["name"],
            "avatar": r["avatar"],
            "avatar_url": resolve_avatar_path(r["avatar"]),
            "sessions": parse_sessions(r["sessions"]),
        })
    conn.close()
    return render_template("admin_judges.html", judges=judges)


@app.route("/admin/judge/<int:judge_id>/edit", methods=["GET", "POST"])
def admin_judge_edit(judge_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM judges WHERE id=?", (judge_id,)).fetchone()
    if not row:
        conn.close()
        return "评委不存在", 404

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        avatar_text = request.form.get("avatar", "").strip()
        avatar_file = request.files.get("avatar_file")
        sessions_list = request.form.getlist("sessions")
        if not name:
            flash("评委姓名不能为空")
        else:
            avatar_value = row["avatar"]
            if avatar_file and avatar_file.filename:
                avatar_value = save_cropped_avatar(avatar_file, f"judge{judge_id}")
            elif avatar_text:
                avatar_value = crop_avatar_file_in_uploads(avatar_text)
            valid_sess = {str(s) for s in get_available_sessions()}
            sessions_str = ",".join(s for s in sessions_list if s in valid_sess)
            conn.execute("UPDATE judges SET name=?, avatar=?, sessions=? WHERE id=?",
                         (name, avatar_value, sessions_str, judge_id))
            conn.commit()
            conn.close()
            flash("评委信息已更新")
            return redirect(url_for("admin_judges"))

    judge = {
        "id": row["id"],
        "name": row["name"],
        "avatar": row["avatar"],
        "avatar_url": resolve_avatar_path(row["avatar"]),
        "sessions": parse_sessions(row["sessions"]),
    }
    conn.close()
    return render_template("admin_judge_edit.html", judge=judge)


@app.route("/admin/judge/<int:judge_id>/delete", methods=["POST"])
def admin_judge_delete(judge_id):
    conn = get_db()
    conn.execute("DELETE FROM scores WHERE judge_id=?", (judge_id,))
    conn.execute("DELETE FROM judges WHERE id=?", (judge_id,))
    conn.commit()
    conn.close()
    flash("评委及其评分已删除")
    return redirect(url_for("admin_judges"))


@app.route("/admin/display_settings", methods=["GET", "POST"])
def admin_display_settings():
    if request.method == "POST":
        show_avatar = "1" if request.form.get("show_judge_avatar") == "on" else "0"
        font_color = (request.form.get("font_color") or "#FFFFFF").strip()
        judge_name_fs = (request.form.get("judge_name_fs") or "1.0").strip()
        judge_score_fs = (request.form.get("judge_score_fs") or "1.4").strip()
        final_score_fs = (request.form.get("final_score_fs") or "5.0").strip()
        class_name_fs = (request.form.get("class_name_fs") or "2.0").strip()

        for k, v in [
            ("show_judge_avatar", show_avatar),
            ("font_color", font_color),
            ("judge_name_fs", judge_name_fs),
            ("judge_score_fs", judge_score_fs),
            ("final_score_fs", final_score_fs),
            ("class_name_fs", class_name_fs),
        ]:
            set_setting(k, v)

        flash("展示设置已保存")
        return redirect(url_for("admin_display_settings"))

    cfg = get_display_settings()
    return render_template("admin_display_settings.html", cfg=cfg)


@app.route("/awards/<int:session_no>")
def awards(session_no):
    cfg = get_award_cfg()
    if not cfg["navigation"]:
        return redirect(url_for("results_by_session", session_no=session_no))
    return redirect(url_for("awards_tier", session_no=session_no, tier=cfg["navigation"][0]))


@app.route("/awards/<int:session_no>/<tier>", methods=["GET"])
def awards_tier(session_no, tier):
    cfg = get_award_cfg()
    if tier not in cfg["labels"]:
        return "无效奖项", 404

    conn = get_db()
    rows = conn.execute("""
        SELECT c.id, c.name, c.program_name, c.session, c.order_no, s.total
        FROM classes c
        LEFT JOIN scores s ON s.class_id = c.id
        WHERE c.session=?
        ORDER BY c.order_no, c.id
    """, (session_no,)).fetchall()
    conn.close()

    agg = {}
    for r in rows:
        cid = r["id"]
        if cid not in agg:
            agg[cid] = {"id": r["id"], "name": r["name"], "program_name": r["program_name"], "totals": []}
        agg[cid]["totals"].append(r["total"])

    score_mode = get_score_calc_mode()
    ranked_pairs = []
    id2name = {}
    for v in agg.values():
        ts = [t for t in v["totals"] if t is not None]
        if not ts:
            continue
        avg_trim = trimmed_average(ts, mode=score_mode)
        ranked_pairs.append((v["id"], avg_trim))
        id2name[v["id"]] = v["name"]
    ranked_pairs.sort(key=lambda x: x[1], reverse=True)

    award_sets = compute_award_sets(ranked_pairs, cfg)

    winners_ids = award_sets[tier]
    winners = []
    for cid, sc in ranked_pairs:
        if cid in winners_ids:
            winners.append({"id": cid, "name": id2name.get(cid, str(cid)), "avg_score": sc})

    bg_url = get_awards_bg(session_no, tier)
    nav = cfg["navigation"]
    idx = nav.index(tier)
    prev_tier = nav[idx - 1]
    next_tier = nav[(idx + 1) % len(nav)]

    return render_template("awards_tier.html",
                           session_no=session_no,
                           tier=tier,
                           tier_label=cfg["labels"][tier],
                           winners=winners,
                           bg_url=bg_url,
                           prev_tier=prev_tier,
                           next_tier=next_tier,
                           award_tiers=cfg["tiers"])


# ============================ 路由：PK 模式 ============================

@app.route("/judge/pk/list")
def judge_pk_list():
    judge_id = session.get("judge_id")
    active_session = session.get("active_session")
    if not judge_id:
        return redirect(url_for("judge_select"))
    if not active_session:
        return redirect(url_for("judge_select_session"))
    if get_setting(f"session_type_{active_session}", "score") != "pk":
        return redirect(url_for("judge_classes"))

    conn = get_db()
    judge_row = conn.execute("SELECT sessions FROM judges WHERE id=?", (judge_id,)).fetchone()
    if not judge_row or active_session not in parse_sessions(judge_row["sessions"]):
        conn.close()
        flash("您未被分配到该场次")
        return redirect(url_for("judge_select_session"))

    matches = conn.execute("""
        SELECT m.id, m.order_no, m.votes_a, m.votes_b, m.winner_id,
               ca.id AS a_id, ca.name AS a_name,
               cb.id AS b_id, cb.name AS b_name
        FROM pk_matches m
        JOIN classes ca ON ca.id = m.class_a_id
        JOIN classes cb ON cb.id = m.class_b_id
        WHERE m.session_no = ?
        ORDER BY m.order_no, m.id
    """, (active_session,)).fetchall()
    conn.close()

    participants = []
    for m in matches:
        participants.append({
            "match_id": m["id"],
            "class_id": m["a_id"],
            "name": m["a_name"],
            "votes": m["votes_a"],
            "opponent_name": m["b_name"],
            "is_winner": m["winner_id"] == m["a_id"],
        })
        participants.append({
            "match_id": m["id"],
            "class_id": m["b_id"],
            "name": m["b_name"],
            "votes": m["votes_b"],
            "opponent_name": m["a_name"],
            "is_winner": m["winner_id"] == m["b_id"],
        })

    return render_template("pk_vote_list.html",
                           participants=participants,
                           active_session=active_session)


def _pk_auto_winner(conn, match_id):
    """根据当前票数自动计算并写入 winner_id；平票则清空。"""
    m = conn.execute("SELECT * FROM pk_matches WHERE id=?", (match_id,)).fetchone()
    if not m:
        return
    if m["votes_a"] > m["votes_b"]:
        conn.execute("UPDATE pk_matches SET winner_id=? WHERE id=?", (m["class_a_id"], match_id))
    elif m["votes_b"] > m["votes_a"]:
        conn.execute("UPDATE pk_matches SET winner_id=? WHERE id=?", (m["class_b_id"], match_id))
    else:
        conn.execute("UPDATE pk_matches SET winner_id=NULL WHERE id=?", (match_id,))


@app.route("/judge/pk/vote/<int:class_id>", methods=["GET", "POST"])
def judge_pk_vote(class_id):
    judge_id = session.get("judge_id")
    active_session = session.get("active_session")
    if not judge_id:
        return redirect(url_for("judge_select"))
    if not active_session:
        return redirect(url_for("judge_select_session"))

    conn = get_db()
    match = conn.execute("""
        SELECT * FROM pk_matches
        WHERE session_no = ? AND (class_a_id = ? OR class_b_id = ?)
        LIMIT 1
    """, (active_session, class_id, class_id)).fetchone()
    if not match:
        conn.close()
        flash("该选手没有对应的 PK 对决")
        return redirect(url_for("judge_pk_list"))

    class_row = conn.execute("SELECT * FROM classes WHERE id=?", (class_id,)).fetchone()
    if not class_row:
        conn.close()
        return "选手不存在", 404

    if request.method == "POST":
        try:
            votes = max(0, int(request.form.get("votes", "0") or "0"))
        except ValueError:
            votes = 0
        if match["class_a_id"] == class_id:
            conn.execute("UPDATE pk_matches SET votes_a=? WHERE id=?", (votes, match["id"]))
        else:
            conn.execute("UPDATE pk_matches SET votes_b=? WHERE id=?", (votes, match["id"]))
        _pk_auto_winner(conn, match["id"])
        conn.commit()
        conn.close()
        flash(f"已更新「{class_row['name']}」票数：{votes}")
        return redirect(url_for("judge_pk_list"))

    current_votes = match["votes_a"] if match["class_a_id"] == class_id else match["votes_b"]
    opponent_id = match["class_b_id"] if match["class_a_id"] == class_id else match["class_a_id"]
    opp = conn.execute("SELECT name FROM classes WHERE id=?", (opponent_id,)).fetchone()
    conn.close()

    return render_template("pk_vote_entry.html",
                           class_row=class_row,
                           current_votes=current_votes,
                           opponent_name=opp["name"] if opp else "未知",
                           active_session=active_session)


@app.route("/pk/display/<int:match_id>")
def pk_display(match_id):
    conn = get_db()
    match = conn.execute("""
        SELECT m.*, ca.name AS a_name, cb.name AS b_name
        FROM pk_matches m
        JOIN classes ca ON ca.id = m.class_a_id
        JOIN classes cb ON cb.id = m.class_b_id
        WHERE m.id = ?
    """, (match_id,)).fetchone()
    if not match:
        conn.close()
        return "对决不存在", 404
    conn.close()
    bg_url = get_bg_url(match["session_no"])
    display_cfg = get_display_settings()
    return render_template("pk_display.html",
                           match=match,
                           bg_url=bg_url,
                           display_cfg=display_cfg)


@app.route("/admin/pk/<int:session_no>", methods=["GET", "POST"])
def admin_pk(session_no):
    if session_no not in get_available_sessions():
        return "无效场次", 404
    if get_setting(f"session_type_{session_no}", "score") != "pk":
        flash("该场次不是 PK 模式，请先在比赛设置中将其改为 PK 模式")
        return redirect(url_for("admin_home"))

    conn = get_db()
    if request.method == "POST":
        a_id_s = request.form.get("class_a_id", "")
        b_id_s = request.form.get("class_b_id", "")
        try:
            a_id, b_id = int(a_id_s), int(b_id_s)
        except ValueError:
            flash("请选择两位选手")
            conn.close()
            return redirect(url_for("admin_pk", session_no=session_no))
        if a_id == b_id:
            flash("左右选手不能相同")
            conn.close()
            return redirect(url_for("admin_pk", session_no=session_no))
        try:
            order_no = int(request.form.get("order_no", "0") or "0")
        except ValueError:
            order_no = 0
        conn.execute("""
            INSERT INTO pk_matches(session_no, order_no, class_a_id, class_b_id)
            VALUES(?, ?, ?, ?)
        """, (session_no, order_no, a_id, b_id))
        conn.commit()
        flash("对决已添加")
        conn.close()
        return redirect(url_for("admin_pk", session_no=session_no))

    matches = conn.execute("""
        SELECT m.id, m.order_no, m.votes_a, m.votes_b, m.winner_id,
               ca.id AS a_id, ca.name AS a_name,
               cb.id AS b_id, cb.name AS b_name
        FROM pk_matches m
        JOIN classes ca ON ca.id = m.class_a_id
        JOIN classes cb ON cb.id = m.class_b_id
        WHERE m.session_no = ?
        ORDER BY m.order_no, m.id
    """, (session_no,)).fetchall()

    paired_ids = set()
    for m in matches:
        paired_ids.add(m["a_id"])
        paired_ids.add(m["b_id"])

    # 可选选手：全库所有选手（支持跨场复用），已配对的排在后面
    all_classes = conn.execute(
        "SELECT id, name, session FROM classes ORDER BY session, order_no, id"
    ).fetchall()
    conn.close()

    available_classes = [c for c in all_classes if c["id"] not in paired_ids]

    return render_template("admin_pk.html",
                           session_no=session_no,
                           matches=matches,
                           available_classes=available_classes)


@app.route("/admin/pk/match/<int:match_id>/winner", methods=["POST"])
def admin_pk_winner(match_id):
    conn = get_db()
    match = conn.execute("SELECT * FROM pk_matches WHERE id=?", (match_id,)).fetchone()
    if not match:
        conn.close()
        return redirect(url_for("admin_home"))
    winner_val = request.form.get("winner_id", "")
    if winner_val == "clear":
        conn.execute("UPDATE pk_matches SET winner_id=NULL WHERE id=?", (match_id,))
        flash("已取消晋级标记")
    else:
        try:
            wid = int(winner_val)
        except ValueError:
            wid = 0
        if wid in (match["class_a_id"], match["class_b_id"]):
            conn.execute("UPDATE pk_matches SET winner_id=? WHERE id=?", (wid, match_id))
            flash("晋级已标记")
        else:
            flash("无效操作")
    conn.commit()
    sess = match["session_no"]
    conn.close()
    return redirect(url_for("admin_pk", session_no=sess))


@app.route("/admin/pk/match/<int:match_id>/votes", methods=["POST"])
def admin_pk_votes(match_id):
    """后台手动修改票数，自动重新计算晋级"""
    conn = get_db()
    match = conn.execute("SELECT * FROM pk_matches WHERE id=?", (match_id,)).fetchone()
    if not match:
        conn.close()
        return redirect(url_for("admin_home"))
    try:
        va = max(0, int(request.form.get("votes_a", "0") or "0"))
        vb = max(0, int(request.form.get("votes_b", "0") or "0"))
    except ValueError:
        va, vb = match["votes_a"], match["votes_b"]
    conn.execute("UPDATE pk_matches SET votes_a=?, votes_b=? WHERE id=?", (va, vb, match_id))
    _pk_auto_winner(conn, match_id)
    conn.commit()
    sess = match["session_no"]
    conn.close()
    flash("票数已更新")
    return redirect(url_for("admin_pk", session_no=sess))


@app.route("/admin/pk/match/<int:match_id>/delete", methods=["POST"])
def admin_pk_delete(match_id):
    conn = get_db()
    match = conn.execute("SELECT session_no FROM pk_matches WHERE id=?", (match_id,)).fetchone()
    sess = match["session_no"] if match else 1
    conn.execute("DELETE FROM pk_matches WHERE id=?", (match_id,))
    conn.commit()
    conn.close()
    flash("对决已删除")
    return redirect(url_for("admin_pk", session_no=sess))


# ============================ 路由：数据导入 ============================

import csv
import io

# CSV 列名映射：同时支持中文和原英文
_CLASS_COL = {
    "name":         ("名称", "name"),
    "session":      ("场次", "session"),
    "order_no":     ("出场顺序", "order_no"),
    "program_name": ("节目名称", "program_name"),
    "class":        ("班级",),
    "person":       ("姓名",),
}
_JUDGE_COL = {
    "name":     ("姓名", "name"),
    "sessions": ("参与场次", "sessions"),
    "avatar":   ("头像文件名", "avatar"),
}


def _get_col(row, *keys):
    """从 row 中按多个候选列名取第一个非空值"""
    for k in keys:
        v = row.get(k)
        if v is not None:
            return v.strip()
    return ""


def _normalize_class_label(value):
    """兼容班级文本和 Excel 导出的编号格式，如 701 / 701.0。"""
    text = (value or "").strip()
    if not text:
        return ""
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text


def _csv_response(rows, filename):
    """把列表行输出为 UTF-8-BOM CSV（Excel 直接打开不乱码）"""
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in rows:
        w.writerow(r)
    data = "﻿" + buf.getvalue()          # BOM
    return Response(
        data,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment;filename={filename}"}
    )


def _read_csv_rows(file_storage):
    """读取上传的 CSV，兼容 UTF-8/GB18030 等常见 Excel 编码。"""
    data = file_storage.read()
    last_error = None
    for encoding in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            raw = data.decode(encoding)
            reader = csv.DictReader(io.StringIO(raw))
            rows = list(reader)
            return reader, rows
        except UnicodeDecodeError as e:
            last_error = e
        except Exception as e:
            raise ValueError(f"CSV 格式无效：{e}") from e
    raise ValueError(f"无法识别文件编码，请将 CSV 保存为 UTF-8 或 GBK/ANSI 后重试：{last_error}")


@app.route("/admin/template/classes.csv")
def template_classes_csv():
    mode = get_setting("import_mode", "class")
    num_sess = get_num_sessions()
    if mode == "person":
        rows = [
            ["班级", "姓名", "场次", "出场顺序", "节目名称"],
            ["七年级1班", "张三", "1",    "1", "（可留空）"],
            ["701",       "李四", "1,2",  "2", "（同时参加第1、2场）"],
            ["八年级1班", "王五", "all",  "",  "（参加所有场次）"],
            ["九年级1班", "赵六", "",     "",  "（留空→待分配）"],
        ]
    else:
        rows = [
            ["名称", "场次", "出场顺序", "节目名称"],
            ["701",  "1",    "1",        "（可留空）"],
            ["702",  "1,2",  "2",        "（同时参加第1、2场）"],
            ["703",  "all",  "",         "（参加所有场次）"],
            ["704",  "",     "",         "（留空→待分配）"],
        ]
    return _csv_response(rows, "classes_template.csv")


@app.route("/admin/template/judges.csv")
def template_judges_csv():
    rows = [
        ["姓名", "参与场次", "头像文件名"],
        ["张三", "1,2", "judge1.jpg"],
        ["李四", "1", "judge2.png"],
        ["王五", "2", ""],
    ]
    return _csv_response(rows, "judges_template.csv")


@app.route("/admin/import", methods=["GET"])
def admin_import():
    conn = get_db()
    class_cnt = conn.execute("SELECT COUNT(*) FROM classes").fetchone()[0]
    judge_cnt = conn.execute("SELECT COUNT(*) FROM judges").fetchone()[0]
    score_cnt = conn.execute("SELECT COUNT(*) FROM scores").fetchone()[0]
    conn.close()
    import_mode = get_setting("import_mode", "class")
    return render_template("admin_import.html",
                           class_cnt=class_cnt,
                           judge_cnt=judge_cnt,
                           score_cnt=score_cnt,
                           import_mode=import_mode,
                           num_sessions=get_num_sessions())


@app.route("/admin/import/classes", methods=["POST"])
def import_classes():
    mode = get_setting("import_mode", "class")  # "class" 或 "person"
    file = request.files.get("csv_file")
    if not file or not file.filename:
        flash("请先选择 CSV 文件")
        return redirect(url_for("admin_import"))

    overwrite = request.form.get("overwrite") == "1"

    try:
        reader, rows = _read_csv_rows(file)
    except Exception as e:
        flash(f"文件解析失败：{e}")
        return redirect(url_for("admin_import"))

    if not rows:
        flash("CSV 文件内容为空")
        return redirect(url_for("admin_import"))

    fields = reader.fieldnames or []
    # 场次列可选；名称列必须
    if mode == "person":
        if "班级" not in fields and "name" not in fields:
            flash("CSV 缺少必要列：班级")
            return redirect(url_for("admin_import"))
        if "姓名" not in fields:
            flash("CSV 缺少必要列：姓名")
            return redirect(url_for("admin_import"))
    else:
        if "名称" not in fields and "name" not in fields:
            flash("CSV 缺少必要列：名称（或 name）")
            return redirect(url_for("admin_import"))

    conn = get_db()
    if overwrite:
        conn.execute("DELETE FROM scores")
        conn.execute("DELETE FROM classes")
        try:
            conn.execute("DELETE FROM sqlite_sequence WHERE name='classes'")
            conn.execute("DELETE FROM sqlite_sequence WHERE name='scores'")
        except Exception:
            pass

    ok, skip = 0, 0
    errors = []
    available_sess = get_available_sessions()
    num_sess = get_num_sessions()
    has_session_col = "场次" in fields or "session" in fields

    for i, row in enumerate(rows, start=2):
        # ── 解析名称 ──────────────────────────────────────────────
        if mode == "person":
            class_part  = _normalize_class_label(_get_col(row, "班级", "name"))
            person_part = _get_col(row, "姓名")
            if not class_part or not person_part:
                errors.append(f"第 {i} 行跳过（班级或姓名为空）")
                skip += 1
                continue
            name = f"{class_part} {person_part}"
        else:
            name = _get_col(row, "名称", "name")
            if not name:
                errors.append(f"第 {i} 行跳过（名称为空）")
                skip += 1
                continue

        try:
            order_no = int(_get_col(row, "出场顺序", "order_no") or 0)
        except ValueError:
            order_no = 0
        program_name = _get_col(row, "节目名称", "program_name") or None

        # ── 解析场次：空→待分配(0)，all→全部场次，1/1,2→指定场次 ──
        if not has_session_col:
            target_sessions = [0]
        else:
            session_val = _get_col(row, "场次", "session").strip()
            if not session_val:
                target_sessions = [0]
            elif session_val.lower() == "all":
                target_sessions = available_sess[:]
            else:
                parts = [p.strip() for p in session_val.split(",") if p.strip()]
                target_sessions = []
                bad = []
                for p in parts:
                    try:
                        n = int(p)
                        if n in available_sess:
                            target_sessions.append(n)
                        else:
                            bad.append(p)
                    except ValueError:
                        bad.append(p)
                if bad:
                    errors.append(f"第 {i} 行：场次值 {bad} 超出范围（1-{num_sess}），已忽略")
                if not target_sessions:
                    errors.append(f"第 {i} 行跳过（无有效场次值）")
                    skip += 1
                    continue

        for sess in target_sessions:
            conn.execute(
                "INSERT INTO classes(name, order_no, session, program_name) VALUES(?,?,?,?)",
                (name, order_no, sess, program_name)
            )
        ok += len(target_sessions)

    conn.commit()
    conn.close()

    msg = f"参赛对象导入完成：成功 {ok} 条，跳过 {skip} 条。"
    if errors:
        msg += " 详情：" + "；".join(errors[:5])
        if len(errors) > 5:
            msg += f"……（共 {len(errors)} 行有问题）"
    flash(msg)
    return redirect(url_for("admin_import"))


@app.route("/admin/import/judges", methods=["POST"])
def import_judges():
    """
    CSV 必须字段：name
    可选字段：sessions（默认 1,2）, avatar（文件名）
    sessions 值：1、2、或 1,2
    """
    file = request.files.get("csv_file")
    if not file or not file.filename:
        flash("请先选择 CSV 文件")
        return redirect(url_for("admin_import"))

    overwrite = request.form.get("overwrite") == "1"
    uploaded_avatar_map = {}
    for avatar_file in request.files.getlist("avatar_files"):
        if not avatar_file or not avatar_file.filename:
            continue
        original_name = os.path.basename(avatar_file.filename)
        try:
            uploaded_avatar_map[original_name] = save_cropped_avatar(avatar_file, "judge")
        except Exception as e:
            flash(f"头像处理失败：{original_name}，{e}")
            return redirect(url_for("admin_import"))

    try:
        reader, rows = _read_csv_rows(file)
    except Exception as e:
        flash(f"文件解析失败：{e}")
        return redirect(url_for("admin_import"))

    if not rows:
        flash("CSV 文件内容为空")
        return redirect(url_for("admin_import"))

    fields = reader.fieldnames or []
    if "姓名" not in fields and "name" not in fields:
        flash("CSV 缺少必要列：姓名（或 name）")
        return redirect(url_for("admin_import"))

    conn = get_db()
    if overwrite:
        conn.execute("DELETE FROM scores")
        conn.execute("DELETE FROM judges")
        try:
            conn.execute("DELETE FROM sqlite_sequence WHERE name='judges'")
            conn.execute("DELETE FROM sqlite_sequence WHERE name='scores'")
        except Exception:
            pass

    ok, skip = 0, 0
    errors = []
    for i, row in enumerate(rows, start=2):
        name = _get_col(row, "姓名", "name")
        if not name:
            errors.append(f"第 {i} 行跳过（姓名为空）")
            skip += 1
            continue
        sessions_raw = _get_col(row, "参与场次", "sessions")
        valid_sess_imp = {str(s) for s in get_available_sessions()}
        if sessions_raw:
            parts = [s.strip() for s in sessions_raw.split(",") if s.strip()]
            sessions_str = ",".join(p for p in parts if p in valid_sess_imp)
        else:
            sessions_str = ""
        if not sessions_str:
            sessions_str = ",".join(str(s) for s in get_available_sessions())
        avatar = _get_col(row, "头像文件名", "avatar") or None
        if avatar:
            avatar = uploaded_avatar_map.get(os.path.basename(avatar), avatar)
            avatar = crop_avatar_file_in_uploads(avatar)
        conn.execute(
            "INSERT INTO judges(name, sessions, avatar) VALUES(?,?,?)",
            (name, sessions_str, avatar)
        )
        ok += 1

    conn.commit()
    conn.close()

    msg = f"评委导入完成：成功 {ok} 条，跳过 {skip} 条。"
    if errors:
        msg += " 详情：" + "；".join(errors[:5])
    flash(msg)
    return redirect(url_for("admin_import"))


@app.route("/admin/clear_data", methods=["POST"])
def admin_clear_data():
    """清空评分/班级/评委（保留所有设置），需 POST + 确认字段"""
    confirm = request.form.get("confirm_clear")
    if confirm != "CLEAR":
        flash("清空操作需输入确认码 CLEAR，已取消。")
        return redirect(url_for("admin_import"))

    target = request.form.get("target", "all")
    conn = get_db()

    if target in ("scores", "all"):
        conn.execute("DELETE FROM scores")
        try:
            conn.execute("DELETE FROM sqlite_sequence WHERE name='scores'")
        except Exception:
            pass

    if target in ("classes", "all"):
        conn.execute("DELETE FROM scores")
        conn.execute("DELETE FROM classes")
        for t in ("scores", "classes"):
            try:
                conn.execute(f"DELETE FROM sqlite_sequence WHERE name='{t}'")
            except Exception:
                pass

    if target in ("judges", "all"):
        conn.execute("DELETE FROM scores")
        conn.execute("DELETE FROM judges")
        for t in ("scores", "judges"):
            try:
                conn.execute(f"DELETE FROM sqlite_sequence WHERE name='{t}'")
            except Exception:
                pass

    if target == "all":
        conn.execute("DELETE FROM scores")
        conn.execute("DELETE FROM classes")
        conn.execute("DELETE FROM judges")
        for t in ("scores", "classes", "judges"):
            try:
                conn.execute(f"DELETE FROM sqlite_sequence WHERE name='{t}'")
            except Exception:
                pass

    conn.commit()
    conn.close()

    labels = {"scores": "评分", "classes": "参赛对象", "judges": "评委", "all": "全部数据"}
    flash(f"已清空：{labels.get(target, target)}（设置保留不变）")
    return redirect(url_for("admin_import"))


# ============================ 主入口 ============================

def _disable_quick_edit():
    """关闭 Windows 控制台快速编辑模式，防止鼠标点击窗口导致进程挂起。"""
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-10)          # STD_INPUT_HANDLE
        mode = ctypes.c_ulong()
        kernel32.GetConsoleMode(handle, ctypes.byref(mode))
        # 去除 ENABLE_QUICK_EDIT_MODE(0x40) 和 ENABLE_MOUSE_INPUT(0x10)
        kernel32.SetConsoleMode(handle, mode.value & ~0x40 & ~0x10)
    except Exception:
        pass


if __name__ == "__main__":
    import webbrowser, threading
    _disable_quick_edit()
    port = 5000
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}/admin")).start()
    print(f"服务已启动  →  http://127.0.0.1:{port}")
    print("按 Ctrl+C 停止服务")
    app.run(host="0.0.0.0", port=port, debug=False)
