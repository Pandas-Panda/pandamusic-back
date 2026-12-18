from functools import wraps
from flask import request, jsonify, g
from utils.jwt_helper import verify_token
from db.connection import get_db_conn

def require_jwt(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')
        if not auth_header.startswith('Bearer '):
            return jsonify({'success': False, 'error': 'Missing token'}), 401

        token = auth_header.split(' ', 1)[1]
        payload = verify_token(token, token_type='access')

        if not payload:
            return jsonify({'success': False, 'error': 'Invalid or expired token'}), 401

        user_id = payload['user_id']
        token_session_id = payload.get('session_id')

        # Tokens issued before the session-id system don't carry this
        # claim at all. Let those through once, untouched — every new
        # login from here on mints a token with a real session_id and
        # gets full enforcement below.
        if token_session_id is not None:
            # Check this token's session is still the account's active one.
            # If it was signed out, deleted, or replaced elsewhere, this will
            # no longer match and the request is rejected — even though the
            # JWT itself hasn't expired yet.
            conn = cur = None
            try:
                conn = get_db_conn()
                cur = conn.cursor()
                cur.execute(
                    "SELECT active_session_id FROM users WHERE id = %s",
                    (user_id,)
                )
                row = cur.fetchone()

                if not row:
                    return jsonify({'success': False, 'error': 'User not found'}), 404

                current_session_id = row[0]

                if not current_session_id or current_session_id != token_session_id:
                    return jsonify({
                        'success': False,
                        'error': 'Session invalidated',
                        'code': 'SESSION_INVALIDATED'
                    }), 401
            finally:
                if cur: cur.close()
                if conn: conn.close()

        # Make user_id and email available to the route via flask.g
        g.user_id = user_id
        g.email   = payload['email']
        return f(*args, **kwargs)

    return decorated