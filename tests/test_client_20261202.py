import json
from pathlib import Path

import pytest


def test_engine_update_requires_its_own_exact_registration():
    from mm_assist.knowledge_paths import ui_config
    from mm_assist.memory import client_build

    previous = json.loads((Path(__file__).parent / 'fixtures/client_20261125_layout.json').read_text(encoding='utf-8'))
    files = {
        **previous['files'],
        'UnityPlayer.dll': 'b1ef9f51407c9133b669571dbe7d42c61366ec9bb323d2e1a152e9b00e158213',
    }
    registry = json.loads(ui_config('il2cpp_client_builds.json').read_text(encoding='utf-8'))['builds']
    digest = client_build.configuration_digest()
    assert client_build.select_build(files, digest, registry) == 'tw-20261202-unity-b1ef9f51'
    historical = next(row for row in registry if row['id'] == 'tw-20261125-acfcc855')
    assert client_build.select_build(previous['files'], historical['config_sha256'], registry) == historical['id']
    with pytest.raises(client_build.BuildRejected, match='configuration_changed'):
        client_build.select_build(previous['files'], digest, registry)
    with pytest.raises(client_build.BuildRejected, match='client_build_unregistered'):
        client_build.select_build({**files, 'UnityPlayer.dll': '0' * 64}, digest, registry)
    with pytest.raises(client_build.BuildRejected, match='configuration_changed'):
        client_build.select_build(files, '0' * 64, registry)
