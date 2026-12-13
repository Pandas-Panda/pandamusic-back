from flask import Blueprint, request, jsonify, g
from db.connection import get_db_conn
from utils.auth_middleware import require_jwt
from datetime import datetime

games_bp = Blueprint('games', __name__)

VALID_GAMES = ('2048', 'blocks', 'arrow')


# ─── Submit Score ────────────────────────────────────────────────────
@games_bp.route('/games/score', methods=['POST'])
@require_jwt
def submit_score():
    conn = cur = None
    try:
        data  = request.get_json()
        game  = (data.get('game') or '').strip()
        score = data.get('score', 0)

        if game not in VALID_GAMES:
            return jsonify({'success': False, 'error': f'game must be one of {VALID_GAMES}'}), 400
        if not isinstance(score, int) or score <= 0:
            return jsonify({'success': False, 'error': 'Invalid score'}), 400

        month = datetime.now().strftime('%Y-%m')

        conn = get_db_conn()
        cur  = conn.cursor()

        cur.execute("SELECT name, email FROM users WHERE id = %s", (g.user_id,))
        row  = cur.fetchone()
        name = (row[0] or row[1] or 'Panda') if row else 'Panda'

        # One row per (user_id, game, month) — only overwrite if new score is higher
        cur.execute(
            """
            INSERT INTO game_scores (user_id, name, game, score, month, submitted_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
            ON CONFLICT (user_id, game, month)
            DO UPDATE SET
                score = GREATEST(game_scores.score, EXCLUDED.score),
                name = EXCLUDED.name,
                submitted_at = CASE
                    WHEN EXCLUDED.score > game_scores.score THEN NOW()
                    ELSE game_scores.submitted_at
                END
            """,
            (g.user_id, name, game, score, month)
        )
        conn.commit()
        return jsonify({'success': True})

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Leaderboard (current calendar month) ────────────────────────────
@games_bp.route('/games/leaderboard', methods=['GET'])
@require_jwt
def leaderboard():
    conn = cur = None
    try:
        game = request.args.get('game', '').strip()
        if game not in VALID_GAMES:
            return jsonify({'success': False, 'error': f'game must be one of {VALID_GAMES}'}), 400

        month = datetime.now().strftime('%Y-%m')

        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute(
            """
            SELECT user_id, name, score
            FROM game_scores
            WHERE game = %s AND month = %s
            ORDER BY score DESC
            LIMIT 20
            """,
            (game, month)
        )
        rows = cur.fetchall()
        result = [
            {'rank': i + 1, 'name': r[1], 'score': r[2], 'user_id': r[0]}
            for i, r in enumerate(rows)
        ]

        current_user_rank = None
        current_user_score = None
        for entry in result:
            if entry['user_id'] == g.user_id:
                current_user_rank = entry['rank']
                current_user_score = entry['score']
                break

        if current_user_score is None:
            cur.execute(
                "SELECT score FROM game_scores WHERE game = %s AND user_id = %s AND month = %s",
                (game, g.user_id, month)
            )
            row = cur.fetchone()
            current_user_score = row[0] if row else None

        for entry in result:
            entry.pop('user_id', None)

        return jsonify({
            'success': True,
            'leaderboard': result,
            'current_user_rank': current_user_rank,
            'current_user_score': current_user_score,
            'month': month
        })

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── My Scores (current calendar month) ──────────────────────────────
@games_bp.route('/games/my-scores', methods=['GET'])
@require_jwt
def my_scores():
    conn = cur = None
    try:
        month = datetime.now().strftime('%Y-%m')

        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute(
            "SELECT game, score FROM game_scores WHERE user_id = %s AND month = %s",
            (g.user_id, month)
        )
        scores = {r[0]: r[1] for r in cur.fetchall()}
        result = {game: scores.get(game, 0) for game in VALID_GAMES}
        return jsonify({'success': True, 'scores': result})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()