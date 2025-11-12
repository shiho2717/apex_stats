from flask import Flask, render_template, request, redirect, url_for, jsonify
import sqlite3
from datetime import date

app = Flask(__name__)

DB_NAME = "apex_stats.db"


# --- DB関連 -------------------------------------------------
def get_db_connection():
    """DBに接続して接続オブジェクトを返す"""
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row  # 行を dict っぽく扱えるように
    return conn


def init_db():
    """テーブルがなければ作成"""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            played_on TEXT NOT NULL,        -- 日付 "2025-11-06"
            mode TEXT NOT NULL,             -- 'ranked' or 'casual'
            placement INTEGER NOT NULL,     -- 順位
            kills INTEGER NOT NULL,         -- キル数
            damage INTEGER NOT NULL,        -- ダメージ
            rank TEXT,                      -- ランク帯（例: "Gold 2" / "プラチナ4"）
            rp_change INTEGER DEFAULT 0,    -- RP増減値
            memo TEXT                       -- 備考
        )
        """
    )
    conn.commit()
    conn.close()


# アプリ起動時に1回だけテーブル作成
init_db()


# --- ルーティング --------------------------------------------

@app.route("/", methods=["GET", "POST"])
def index():
    # ----------------- POST: フォーム送信時 -----------------
    if request.method == "POST":
    # モード
        mode = request.form.get("mode", "casual")

        # 必須の3つ
        placement = int(request.form["placement"])
        kills = int(request.form["kills"])
        damage = int(request.form["damage"])

        # ランク帯
        rank_text = request.form.get("rank") or None

        # --- ここから RP の処理をちょっとしっかり書く ---
        rp_sign = request.form.get("rp_sign", "+")
        rp_value_str = (request.form.get("rp_value") or "").strip()

        if rp_value_str == "":
            # 何も入力されてなかったら 0 扱い
            rp_change = 0
        else:
            try:
                raw = int(rp_value_str)  # -10 とか 10 とか、そのまま int にする
            except ValueError:
                raw = 0

            # セレクトの符号を優先して「絶対値＋符号」で決める
            if rp_sign == "-":
                rp_change = -abs(raw)  # 常にマイナス
            elif rp_sign == "+":
                rp_change = abs(raw)   # 常にプラス
            else:
                # 万が一 rp_sign が変な値でも、生の値を使う
                rp_change = raw
        # --- RPここまで ---

        # 備考
        memo = request.form.get("memo", "")

        today = date.today().isoformat()

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO matches
            (played_on, mode, placement, kills, damage, rank, rp_change, memo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (today, mode, placement, kills, damage, rank_text, rp_change, memo),
        )
        conn.commit()
        conn.close()

        return redirect(url_for("index"))

    # ----------------- GET: 画面表示時 -----------------
    today = date.today().isoformat()
    conn = get_db_connection()
    cur = conn.cursor()

    # 今日の試合一覧
    cur.execute(
        "SELECT * FROM matches WHERE played_on = ? ORDER BY id DESC",
        (today,),
    )
    matches = cur.fetchall()

    # 今日の全試合の集計（ランク＋カジュアル全部）
    cur.execute(
        """
        SELECT
            COUNT(*) AS matches,
            SUM(CASE WHEN placement = 1 THEN 1 ELSE 0 END) AS wins,
            AVG(kills) AS avg_kills,
            AVG(damage) AS avg_damage
        FROM matches
        WHERE played_on = ?
        """,
        (today,),
    )
    row = cur.fetchone()

    if row is None:
        stats = {
            "matches": 0,
            "wins": 0,
            "avg_kills": 0,
            "avg_damage": 0,
        }
    else:
        total_matches = row["matches"] if row["matches"] is not None else 0
        wins = row["wins"] if row["wins"] is not None else 0
        avg_kills = row["avg_kills"] if row["avg_kills"] is not None else 0
        avg_damage = row["avg_damage"] if row["avg_damage"] is not None else 0

        avg_kills = round(avg_kills, 1) if total_matches > 0 else 0
        avg_damage = round(avg_damage, 1) if total_matches > 0 else 0

        stats = {
            "matches": total_matches,
            "wins": wins,
            "avg_kills": avg_kills,
            "avg_damage": avg_damage,
        }

    # 今日のカジュアルだけの集計
    cur.execute(
        """
        SELECT
            COUNT(*) AS matches,
            SUM(CASE WHEN placement = 1 THEN 1 ELSE 0 END) AS wins,
            AVG(kills) AS avg_kills,
            AVG(damage) AS avg_damage
        FROM matches
        WHERE played_on = ?
          AND mode = 'casual'
        """,
        (today,),
    )
    row_casual = cur.fetchone()

    if row_casual is None:
        casual_stats = {
            "matches": 0,
            "wins": 0,
            "avg_kills": 0,
            "avg_damage": 0,
        }
    else:
        c_matches = row_casual["matches"] if row_casual["matches"] is not None else 0
        c_wins = row_casual["wins"] if row_casual["wins"] is not None else 0
        c_avg_kills = row_casual["avg_kills"] if row_casual["avg_kills"] is not None else 0
        c_avg_damage = row_casual["avg_damage"] if row_casual["avg_damage"] is not None else 0

        c_avg_kills = round(c_avg_kills, 1) if c_matches > 0 else 0
        c_avg_damage = round(c_avg_damage, 1) if c_matches > 0 else 0

        casual_stats = {
            "matches": c_matches,
            "wins": c_wins,
            "avg_kills": c_avg_kills,
            "avg_damage": c_avg_damage,
        }

    # 今日のランクだけの集計（RP込み）
    cur.execute(
        """
        SELECT
            COUNT(*) AS matches,
            SUM(CASE WHEN placement = 1 THEN 1 ELSE 0 END) AS wins,
            AVG(kills) AS avg_kills,
            AVG(damage) AS avg_damage,
            SUM(rp_change) AS total_rp
        FROM matches
        WHERE played_on = ?
          AND mode = 'ranked'
        """,
        (today,),
    )
    row_ranked = cur.fetchone()

    if row_ranked is None or row_ranked["matches"] is None or row_ranked["matches"] == 0:
        ranked_stats = {
            "matches": 0,
            "wins": 0,
            "avg_kills": 0,
            "avg_damage": 0,
            "total_rp": 0,
            "start_rank": "",
            "end_rank": "",
        }
    else:
        r_matches = row_ranked["matches"] if row_ranked["matches"] is not None else 0
        r_wins = row_ranked["wins"] if row_ranked["wins"] is not None else 0
        r_avg_kills = row_ranked["avg_kills"] if row_ranked["avg_kills"] is not None else 0
        r_avg_damage = row_ranked["avg_damage"] if row_ranked["avg_damage"] is not None else 0
        r_total_rp = row_ranked["total_rp"] if row_ranked["total_rp"] is not None else 0

        r_avg_kills = round(r_avg_kills, 1) if r_matches > 0 else 0
        r_avg_damage = round(r_avg_damage, 1) if r_matches > 0 else 0

        # 最初＆最後のランク試合から開始/終了ランクを取る
        cur.execute(
            """
            SELECT rank FROM matches
            WHERE played_on = ?
              AND mode = 'ranked'
            ORDER BY id ASC
            LIMIT 1
            """,
            (today,),
        )
        first_row = cur.fetchone()

        cur.execute(
            """
            SELECT rank FROM matches
            WHERE played_on = ?
              AND mode = 'ranked'
            ORDER BY id DESC
            LIMIT 1
            """,
            (today,),
        )
        last_row = cur.fetchone()

        start_rank = first_row["rank"] if first_row and first_row["rank"] else ""
        end_rank = last_row["rank"] if last_row and last_row["rank"] else ""

        ranked_stats = {
            "matches": r_matches,
            "wins": r_wins,
            "avg_kills": r_avg_kills,
            "avg_damage": r_avg_damage,
            "total_rp": r_total_rp,
            "start_rank": start_rank,
            "end_rank": end_rank,
        }

    conn.close()

    return render_template(
        "index.html",
        matches=matches,
        today=today,
        stats=stats,               # 全モード合計
        casual_stats=casual_stats, # カジュアルのみ
        ranked_stats=ranked_stats, # ランクのみ
    )


# --- OBS用オーバーレイ ------------------------------------

@app.route("/overlay")
def overlay():
    return render_template("overlay.html")

@app.route("/overlay_ranked")
def overlay_ranked():
    return render_template("overlay_ranked.html")



# --- APIたち ------------------------------------------------

# 今日の集計（全モード）
@app.route("/api/today")
def api_today():
    today = date.today().isoformat()
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            COUNT(*) AS matches,
            SUM(CASE WHEN placement = 1 THEN 1 ELSE 0 END) AS wins,
            AVG(kills) AS avg_kills,
            AVG(damage) AS avg_damage
        FROM matches
        WHERE played_on = ?
        """,
        (today,),
    )
    row = cur.fetchone()
    conn.close()

    matches = row["matches"] if row["matches"] is not None else 0
    wins = row["wins"] if row["wins"] is not None else 0
    avg_kills = row["avg_kills"] if row["avg_kills"] is not None else 0
    avg_damage = row["avg_damage"] if row["avg_damage"] is not None else 0

    avg_kills = round(avg_kills, 1) if matches > 0 else 0
    avg_damage = round(avg_damage, 1) if matches > 0 else 0

    return jsonify(
        {
            "date": today,
            "matches": matches,
            "wins": wins,
            "avg_kills": avg_kills,
            "avg_damage": avg_damage,
        }
    )


# 今日のカジュアルだけの集計
@app.route("/api/today_casual")
def api_today_casual():
    today = date.today().isoformat()
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            COUNT(*) AS matches,
            SUM(CASE WHEN placement = 1 THEN 1 ELSE 0 END) AS wins,
            AVG(kills) AS avg_kills,
            AVG(damage) AS avg_damage
        FROM matches
        WHERE played_on = ?
          AND mode = 'casual'
        """,
        (today,),
    )
    row = cur.fetchone()
    conn.close()

    matches = row["matches"] if row["matches"] is not None else 0
    wins = row["wins"] if row["wins"] is not None else 0
    avg_kills = row["avg_kills"] if row["avg_kills"] is not None else 0
    avg_damage = row["avg_damage"] if row["avg_damage"] is not None else 0

    avg_kills = round(avg_kills, 1) if matches > 0 else 0
    avg_damage = round(avg_damage, 1) if matches > 0 else 0

    return jsonify(
        {
            "date": today,
            "mode": "casual",
            "matches": matches,
            "wins": wins,
            "avg_kills": avg_kills,
            "avg_damage": avg_damage,
        }
    )


# 今日のランクだけの集計（RP＋開始/終了ランク付き）
@app.route("/api/today_ranked")
def api_today_ranked():
    today = date.today().isoformat()
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute(
        """
        SELECT
            COUNT(*) AS matches,
            SUM(CASE WHEN placement = 1 THEN 1 ELSE 0 END) AS wins,
            AVG(kills) AS avg_kills,
            AVG(damage) AS avg_damage,
            SUM(rp_change) AS total_rp
        FROM matches
        WHERE played_on = ?
          AND mode = 'ranked'
        """,
        (today,),
    )
    row = cur.fetchone()

    matches = row["matches"] if row["matches"] is not None else 0
    wins = row["wins"] if row["wins"] is not None else 0
    avg_kills = row["avg_kills"] if row["avg_kills"] is not None else 0
    avg_damage = row["avg_damage"] if row["avg_damage"] is not None else 0
    total_rp = row["total_rp"] if row["total_rp"] is not None else 0

    avg_kills = round(avg_kills, 1) if matches > 0 else 0
    avg_damage = round(avg_damage, 1) if matches > 0 else 0

    # 開始ランク（最初のランク試合）
    cur.execute(
        """
        SELECT rank FROM matches
        WHERE played_on = ?
          AND mode = 'ranked'
        ORDER BY id ASC
        LIMIT 1
        """,
        (today,),
    )
    first_row = cur.fetchone()

    # 終了ランク（最後のランク試合）
    cur.execute(
        """
        SELECT rank FROM matches
        WHERE played_on = ?
          AND mode = 'ranked'
        ORDER BY id DESC
        LIMIT 1
        """,
        (today,),
    )
    last_row = cur.fetchone()

    conn.close()

    start_rank = first_row["rank"] if first_row and first_row["rank"] else ""
    end_rank = last_row["rank"] if last_row and last_row["rank"] else ""

    return jsonify(
        {
            "date": today,
            "mode": "ranked",
            "matches": matches,
            "wins": wins,
            "avg_kills": avg_kills,
            "avg_damage": avg_damage,
            "total_rp": total_rp,
            "start_rank": start_rank,
            "end_rank": end_rank,
        }
    )


# 直近3試合
@app.route("/api/recent")
def api_recent():
    today = date.today().isoformat()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, played_on, mode, placement, kills, damage
        FROM matches
        WHERE played_on = ?
        ORDER BY id DESC
        LIMIT 3
        """,
        (today,),
    )
    rows = cur.fetchall()
    conn.close()

    recent = [
        {
            "id": r["id"],               # ← 何戦目か計算の元
            "date": r["played_on"],
            "mode": r["mode"],
            "placement": r["placement"],
            "kills": r["kills"],
            "damage": r["damage"],
        }
        for r in rows
    ]

    return jsonify(recent)

@app.route("/api/recent_ranked")
def api_recent_ranked():
    """今日のランク戦の直近3試合"""
    today = date.today().isoformat()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, played_on, mode, placement, kills, damage, rp_change
        FROM matches
        WHERE played_on = ?
          AND mode = 'ranked'
        ORDER BY id DESC
        LIMIT 3
        """,
        (today,),
    )
    rows = cur.fetchall()
    conn.close()

    recent = [
        {
            "id": r["id"],
            "date": r["played_on"],
            "placement": r["placement"],
            "kills": r["kills"],
            "damage": r["damage"],
            "rp_change": r["rp_change"],
        }
        for r in rows
    ]

    return jsonify(recent)

@app.route("/reset_today", methods=["POST"])
def reset_today():
    """今日の試合データだけ削除"""
    today = date.today().isoformat()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM matches WHERE played_on = ?", (today,))
    conn.commit()
    conn.close()

    return redirect(url_for("index"))



if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=8000, debug=True)
