from flask import Blueprint, request, jsonify, g
from db.connection import get_db_conn
from utils.magic_link_helper import generate_magic_token, send_magic_link, get_expiry
from utils.jwt_helper import generate_access_token, generate_refresh_token, verify_token
from datetime import datetime, timezone
from utils.auth_middleware import require_jwt
import bcrypt
import uuid,re

auth_bp = Blueprint('auth', __name__)

# ─── Send Magic Link ─────────────────────────────────────────────────
@auth_bp.route('/auth/send-magic-link', methods=['POST'])
def send_magic_link_route():
    conn = cur = None
    try:
        data     = request.get_json()
        email    = (data.get('email') or '').strip().lower()
        name     = (data.get('name') or '').strip()
        password = (data.get('password') or '').strip()

        if not email:
            return jsonify({'success': False, 'error': 'Email required'}), 400
        if not name:
            return jsonify({'success': False, 'error': 'Name required'}), 400
        if not password:
            return jsonify({'success': False, 'error': 'Password required'}), 400
        if len(password) < 8:
            return jsonify({'success': False, 'error': 'Password must be at least 8 characters'}), 400
        if not re.search(r'[A-Z]', password):
            return jsonify({'success': False, 'error': 'Password must include at least one uppercase letter'}), 400
        if not re.search(r'[a-z]', password):
            return jsonify({'success': False, 'error': 'Password must include at least one lowercase letter'}), 400
        if not re.search(r'[0-9]', password):
            return jsonify({'success': False, 'error': 'Password must include at least one number'}), 400
        if not re.search(r'[!@#$%^&*(),.?":{}|<>_\-+=\[\]\\/~`;]', password):
            return jsonify({'success': False, 'error': 'Password must include at least one special character'}), 400

        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        token  = generate_magic_token()
        expiry = get_expiry()

        conn = get_db_conn()
        cur  = conn.cursor()

        cur.execute(
            "DELETE FROM magic_links WHERE email = %s AND used = FALSE AND expires_at < %s",
            (email, datetime.now(timezone.utc))
        )
        cur.execute("UPDATE magic_links SET used = TRUE WHERE email = %s AND used = FALSE", (email,))

        cur.execute(
            """INSERT INTO magic_links (email, token, expires_at, name, password_hash)
               VALUES (%s, %s, %s, %s, %s)""",
            (email, token, expiry, name, password_hash)
        )
        conn.commit()

        send_magic_link(email, token, name=name)
        return jsonify({'success': True, 'message': 'Magic link sent to your email'})

    except Exception as e:
        if conn: conn.rollback()
        print(f"SEND MAGIC LINK ERROR: {e}", flush=True)
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()

# ─── Verify Magic Link Token ─────────────────────────────────────────
@auth_bp.route('/auth/verify-magic-link', methods=['GET'])
def verify_magic_link():
    conn = cur = None
    try:
        token = request.args.get('token', '').strip()
        if not token:
            return jsonify({'success': False, 'error': 'Token required'}), 400

        conn = get_db_conn()
        cur  = conn.cursor()

        cur.execute(
            "SELECT email, expires_at, used FROM magic_links WHERE token = %s",
            (token,)
        )
        row = cur.fetchone()

        if not row:
            return jsonify({'success': False, 'error': 'Invalid link'}), 400

        email, expires_at, used = row

        if used:
            return jsonify({'success': False, 'error': 'Link already used'}), 400

        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if now > expires_at:
            # Link expired and was never verified — remove it entirely
            # so no stale/incomplete signup data lingers.
            cur.execute("DELETE FROM magic_links WHERE token = %s", (token,))
            conn.commit()
            return jsonify({'success': False, 'error': 'Link expired. Please sign up again.'}), 400

        # Mark link as used
        cur.execute("UPDATE magic_links SET used = TRUE WHERE token = %s", (token,))

        # Get or create user
        cur.execute("SELECT id, name FROM users WHERE email = %s", (email,))
        user = cur.fetchone()

        if not user:
            cur.execute(
                "SELECT name, password_hash FROM magic_links WHERE token = %s",
                (token,)
            )
            link_meta = cur.fetchone()
            reg_name          = link_meta[0] if link_meta else None
            reg_password_hash = link_meta[1] if link_meta else None

            cur.execute(
                """INSERT INTO users (email, name, password_hash)
                   VALUES (%s, %s, %s)
                   RETURNING id, name""",
                (email, reg_name, reg_password_hash)
            )
            user = cur.fetchone()

        # Mark email as verified
        cur.execute("UPDATE users SET email_verified = TRUE WHERE email = %s", (email,))
        conn.commit()

        # Redirect to app login screen via deep link
        return jsonify({
            'success': True,
            'deep_link': f"pandamusic://verified?email={email}"
        })

    except Exception as e:
        if conn: conn.rollback()
        print(f"VERIFY MAGIC LINK ERROR: {e}", flush=True)
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Refresh Token ────────────────────────────────────────────────────
@auth_bp.route('/auth/refresh-token', methods=['POST'])
def refresh_token():
    conn = cur = None
    try:
        data        = request.get_json()
        refresh_tok = (data.get('refresh_token') or '').strip()
        payload     = verify_token(refresh_tok, token_type='refresh')

        if not payload:
            return jsonify({'success': False, 'error': 'Invalid or expired refresh token'}), 401

        user_id = payload['user_id']

        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute(
            "SELECT email, active_session_id FROM users WHERE id = %s",
            (user_id,)
        )
        row = cur.fetchone()
        if not row:
            return jsonify({'success': False, 'error': 'User not found'}), 404

        email, session_id = row

        # If the account has been signed out (active_session_id cleared)
        # since this refresh token was issued, don't hand out a new
        # access token either.
        if not session_id:
            return jsonify({'success': False, 'error': 'Session invalidated'}), 401

        access_token = generate_access_token(user_id, email, session_id=session_id)
        return jsonify({'success': True, 'token': access_token})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Login (email + password) ────────────────────────────────────────
# Enforces 1 account = 1 device. If the account is already logged in
# somewhere, this is blocked with a clear error rather than silently
# kicking the other device. The user must Sign Out (or Delete Account)
# on the other device first.
@auth_bp.route('/auth/login', methods=['POST'])
def login():
    conn = cur = None
    try:
        data     = request.get_json()
        email    = (data.get('email') or '').strip().lower()
        password = (data.get('password') or '').strip()

        if not email or not password:
            return jsonify({'success': False, 'error': 'Email and password required'}), 400

        conn = get_db_conn()
        cur  = conn.cursor()

        cur.execute(
            """SELECT id, name, password_hash, email_verified, is_logged_in
               FROM users WHERE email = %s""",
            (email,)
        )
        user = cur.fetchone()

        if not user:
            return jsonify({'success': False, 'error': 'Invalid email or password'}), 401

        user_id, name, password_hash, email_verified, is_logged_in = user

        if not email_verified:
            return jsonify({'success': False, 'error': 'Please verify your email first'}), 403

        if not password_hash or not bcrypt.checkpw(password.encode(), password_hash.encode()):
            return jsonify({'success': False, 'error': 'Invalid email or password'}), 401

        if is_logged_in:
            return jsonify({
                'success': False,
                'error': 'This account is already logged in on another device. '
                         'Please sign out there first.',
                'code': 'ALREADY_LOGGED_IN'
            }), 409

        session_id = str(uuid.uuid4())

        cur.execute(
            "UPDATE users SET is_logged_in = TRUE, active_session_id = %s WHERE id = %s",
            (session_id, user_id)
        )
        conn.commit()

        access_token  = generate_access_token(user_id, email, session_id=session_id)
        refresh_token = generate_refresh_token(user_id)

        return jsonify({
            'success':       True,
            'token':         access_token,
            'refresh_token': refresh_token,
            'user': {
                'id':    user_id,
                'email': email,
                'name':  name
            }
        })

    except Exception as e:
        if conn: conn.rollback()
        print(f"LOGIN ERROR: {e}", flush=True)
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Logout ───────────────────────────────────────────────────────────
# Clears the active session so this account can log in elsewhere again.
# The user row itself (and all their data) stays intact.
@auth_bp.route('/auth/logout', methods=['POST'])
@require_jwt
def logout():
    conn = cur = None
    try:
        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute(
            "UPDATE users SET is_logged_in = FALSE, active_session_id = NULL WHERE id = %s",
            (g.user_id,)
        )
        conn.commit()
        return jsonify({'success': True, 'message': 'Signed out'})

    except Exception as e:
        if conn: conn.rollback()
        print(f"LOGOUT ERROR: {e}", flush=True)
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Verify Password ───────────────────────────────────────────────────
# Used to gate sensitive actions (Sign Out, Delete Account) behind a
# re-entered password, without touching login/session state at all.
@auth_bp.route('/auth/verify-password', methods=['POST'])
@require_jwt
def verify_password():
    conn = cur = None
    try:
        data     = request.get_json()
        password = (data.get('password') or '').strip()

        if not password:
            return jsonify({'success': False, 'error': 'Password required'}), 400

        conn = get_db_conn()
        cur  = conn.cursor()
        cur.execute("SELECT password_hash FROM users WHERE id = %s", (g.user_id,))
        row = cur.fetchone()

        if not row or not row[0]:
            return jsonify({'success': False, 'error': 'User not found'}), 404

        password_hash = row[0]

        if not bcrypt.checkpw(password.encode(), password_hash.encode()):
            return jsonify({'success': False, 'error': 'Incorrect password'}), 401

        return jsonify({'success': True})

    except Exception as e:
        print(f"VERIFY PASSWORD ERROR: {e}", flush=True)
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()


# ─── Delete Account ───────────────────────────────────────────────────
# Permanently deletes the user's row (and everything linked to it via
# ON DELETE CASCADE foreign keys, if set up — otherwise clean up
# related rows manually here too). The device must separately wipe its
# own local DB, downloaded files, and cache after this succeeds.
@auth_bp.route('/auth/delete-account', methods=['POST'])
@require_jwt
def delete_account():
    conn = cur = None
    try:
        conn = get_db_conn()
        cur  = conn.cursor()

        cur.execute("SELECT email FROM users WHERE id = %s", (g.user_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({'success': False, 'error': 'User not found'}), 404

        email = row[0]

        # Clean up magic_links rows tied to this email (not linked by
        # user_id, so CASCADE on users won't touch these automatically).
        cur.execute("DELETE FROM magic_links WHERE email = %s", (email,))

        # game_scores.user_id has no NOT NULL / CASCADE guarantee from
        # the schema we saw — delete those rows explicitly too so no
        # orphaned scores are left behind.
        cur.execute("DELETE FROM game_scores WHERE user_id = %s", (g.user_id,))

        # Finally, delete the user row itself.
        cur.execute("DELETE FROM users WHERE id = %s", (g.user_id,))

        conn.commit()
        return jsonify({'success': True, 'message': 'Account deleted'})

    except Exception as e:
        if conn: conn.rollback()
        print(f"DELETE ACCOUNT ERROR: {e}", flush=True)
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        if cur: cur.close()
        if conn: conn.close()