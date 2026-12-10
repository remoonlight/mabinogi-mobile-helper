from mm_assist.memory import process


def test_bound_window_selects_its_process_without_enumeration(monkeypatch):
    monkeypatch.setattr(process,'_GAME_WINDOW',42,raising=False)
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:200 if h==42 else None)
    monkeypatch.setattr(process,'find_pid_by_name',lambda n:100)
    assert process.find_game_pid()==200


def test_closed_bound_window_does_not_switch_to_another_game(monkeypatch):
    monkeypatch.setattr(process,'_GAME_WINDOW',42,raising=False)
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:None)
    monkeypatch.setattr(process,'find_pid_by_name',lambda n:100)
    assert process.find_game_pid() is None


def test_explicit_window_overrides_binding(monkeypatch):
    monkeypatch.setattr(process,'_GAME_WINDOW',42,raising=False)
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:h+100)
    assert process.find_game_pid(hwnd=43)==143


def test_unbound_reader_keeps_process_name_discovery(monkeypatch):
    monkeypatch.setattr(process,'_GAME_WINDOW',0,raising=False)
    monkeypatch.setattr(process,'find_pid_by_name',lambda n:100)
    assert process.find_game_pid()==100


def test_game_frame_binds_the_same_window(monkeypatch):
    from mm_assist.config import AppConfig
    from mm_assist.platform.window import WindowInfo
    from mm_assist.perception import game_frame
    bound=[]
    monkeypatch.setattr(process,'bind_game_window',bound.append,raising=False)
    monkeypatch.setattr(game_frame,'_ACTIVE',None)
    game_frame.ensure_game_frame(AppConfig(),WindowInfo(42,'offline',10,20,1920,1440),persist=False)
    assert bound==[42]
