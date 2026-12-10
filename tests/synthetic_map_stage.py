from test_cloud_header_native import current_map


def native_map_fact(label):
    view, _ = current_map('laert' if label == 'declared_town' else label)
    if label == 'declared_town':
        view.map_resource = 'DeclaredTown'
        view.map_view = {**view.map_view, 'resource_name': view.map_resource,
                         'titles': {'town': '声明城镇'}}
    view.fixture_adapter = 'declared_native_map_stage_for_business_fixture'
    return view


def declare_map_stage(monkeypatch, label):
    monkeypatch.setattr('mm_assist.nav.map_atlas._current_map_observation',
        lambda *a, **kw: native_map_fact(label() if callable(label) else label))
