from flask import Blueprint, jsonify, request

version_bp = Blueprint('version', __name__)

# ─── Update this block whenever you release a new version ───────────
LATEST_VERSION = "1.3.0"   # this IS the minimum required version too
CHANGELOG = [
    "Added offline download manager",
    "Fixed PIN unlock crash on some devices",
    "New sleep timer presets",
]
UPDATE_APK_URL = "https://pandamusicforpandas.netlify.app/releases/pandamusic-1.3.0.apk"
# ──────────────────────────────────────────────────────────────────────

def _version_tuple(v: str):
    return tuple(int(x) for x in v.strip().split("."))

@version_bp.route('/api/version-check', methods=['GET'])
def version_check():
    current = request.args.get('current_version', '0.0.0')

    try:
        current_t = _version_tuple(current)
        latest_t = _version_tuple(LATEST_VERSION)
    except ValueError:
        return jsonify({"error": "invalid version format"}), 400

    force_update = current_t < latest_t

    return jsonify({
        "latest_version": LATEST_VERSION,
        "force_update": force_update,
        "changelog": CHANGELOG,
        "update_apk_url": UPDATE_APK_URL,
    })