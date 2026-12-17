from flask import Blueprint, request, jsonify, g
from db.connection import get_db_conn
from utils.auth_middleware import require_jwt

user_bp = Blueprint('user', __name__)


# ─── Get Profile ─────────────────────────────────────────────────────
@user_bp.route('/user/profile', methods=['GET'])
@require_jwt
def get_profile():
    conn = cur = None
    try:
        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute(
            "SELECT name, email FROM users WHERE id = %s",
            (g.user_id,)
        )
        row = cur.fetchone()
        if not row:
            return jsonify({'success': False, 'error': 'User not found'}), 404

        name, email = row

        return jsonify({
            'success': True,
            'name':    name,
            'email':   email
        })

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Update Profile ───────────────────────────────────────────────────
@user_bp.route('/user/profile', methods=['PUT'])
@require_jwt
def update_profile():
    conn = cur = None
    try:
        data = request.get_json()
        name = (data.get('name') or '').strip()
        if not name:
            return jsonify({'success': False, 'error': 'Name required'}), 400

        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute("UPDATE users SET name = %s WHERE id = %s", (name, g.user_id))
        conn.commit()
        return jsonify({'success': True})

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Register FCM Token ───────────────────────────────────────────────
@user_bp.route('/user/fcm-token', methods=['POST'])
@require_jwt
def register_fcm():
    conn = cur = None
    try:
        data      = request.get_json()
        fcm_token = (data.get('fcm_token') or '').strip()
        if not fcm_token:
            return jsonify({'success': False, 'error': 'fcm_token required'}), 400

        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute("UPDATE users SET fcm_token = %s WHERE id = %s", (fcm_token, g.user_id))
        conn.commit()
        return jsonify({'success': True})

    except Exception as e:
        if conn: conn.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()