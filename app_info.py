"""About Helcyon-WebUI: the running build's version, edition and release status.

`release-version.json` is the single source of truth. The versioning workflow
(scripts/version_state.py, `changelog_docx.py record`) writes it and this module only
reads it, so the About dialog can never drift from the changelogs.
"""
import json
from pathlib import Path

from flask import Blueprint, current_app, jsonify

app_info_bp = Blueprint('app_info', __name__)

GITHUB_URL = 'https://github.com/XeyonAI/Helcyon-WebUI'
STATE_PATH = Path(__file__).resolve().parent / 'release-version.json'


def _clean(value):
    value = str(value).strip() if value is not None else ''
    return value or None


def read_version_info(state_path=STATE_PATH):
    """{'version', 'status'} from the version state; both None when it is missing or unreadable.

    A build is a Release when its development version is the one the published (or
    maintainer-approved) release was built from, and a Development build otherwise.
    A published release is labelled with its public number, which can differ from the
    build number (Free "3.43.3" was built from 3.44.1).
    """
    try:
        state = json.loads(Path(state_path).read_text(encoding='utf-8'))
        if not isinstance(state, dict):
            raise ValueError('version state is not an object')
    except (OSError, ValueError):
        return {'version': None, 'status': None}

    build = _clean(state.get('development_version'))
    if not build:
        return {'version': None, 'status': None}
    approved = _clean(state.get('approved_release'))
    published = _clean(state.get('last_published'))
    if approved and approved == build:
        return {'version': approved, 'status': 'Release'}
    if published and build == _clean(state.get('last_published_build')):
        return {'version': published, 'status': 'Release'}
    return {'version': build, 'status': 'Development'}


def detect_edition(app):
    """'Pro' when Voice Forge is registered, 'Free' when TTS is registered without it, else None.

    Voice Forge is stripped from the Free edition (FREE_BUILD_SPEC section 8), so its route
    is a marker that cannot be set by a stray setting or file.
    """
    endpoints = app.view_functions
    if any(name.endswith('.blend_voice_forge_sources') for name in endpoints):
        return 'Pro'
    if any(name.startswith('tts.') for name in endpoints):
        return 'Free'
    return None


@app_info_bp.route('/api/app-info', methods=['GET'])
def get_app_info():
    info = read_version_info()
    return jsonify({
        'name': 'Helcyon-WebUI',
        'version': info['version'],
        'status': info['status'],
        'edition': detect_edition(current_app),
        'github_url': GITHUB_URL,
    })
