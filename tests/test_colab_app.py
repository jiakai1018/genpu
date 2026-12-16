import csv
import html
import os

import pytest

from genpu.app import colab_app
FIELDS = ["song_id", "title", "artist", "source", "audio_path", "license", "youtube", "yt_offset"]


def make_library(tmp_path, songs, ready=()):
    with open(tmp_path / "songs.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for song_id, title, artist in songs:
            writer.writerow({"song_id": song_id, "title": title, "artist": artist, "source": "upload",
                             "audio_path": "", "license": "", "youtube": "", "yt_offset": ""})
    os.makedirs(tmp_path / "chords", exist_ok=True)
    for song_id in ready:
        (tmp_path / "chords" / f"{song_id}.csv").write_text("start,end,chord\n0,1,C\n", encoding="utf-8")
    return str(tmp_path)


def test_空曲庫回空列表(tmp_path):
    assert colab_app.library_rows(str(tmp_path)) == []


def test_有譜的歌標可用_沒譜的標尚未處理(tmp_path):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹"), ("S002", "新歌", "某人")], ready=["S001"])
    rows = colab_app.library_rows(data)
    assert [r[3] for r in rows] == ["可用", "尚未處理"]
    assert rows[0][:3] == ["S001", "小手拉大手", "梁靜茹"]


def test_關鍵字找得到歌名(tmp_path):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹"), ("S002", "別的歌", "某人")], ready=["S001", "S002"])
    assert [r[0] for r in colab_app.library_rows(data, "小手拉大手")] == ["S001"]
    assert [r[0] for r in colab_app.library_rows(data, "拉大")] == ["S001"]


def test_簡體關鍵字找得到繁體歌手(tmp_path):
    pytest.importorskip("opencc")
    data = make_library(tmp_path, [("S001", "甲", "梁靜茹"), ("S002", "乙", "某人")], ready=["S001", "S002"])
    assert [r[0] for r in colab_app.library_rows(data, "梁静茹")] == ["S001"]


def test_歌手也能搜(tmp_path):
    data = make_library(tmp_path, [("S001", "甲", "周杰倫"), ("S002", "乙", "陳奕迅")], ready=["S001", "S002"])
    assert [r[0] for r in colab_app.library_rows(data, "陳奕迅")] == ["S002"]


def test_iframe_換成對外網址前綴(tmp_path, monkeypatch):
    data = make_library(tmp_path, [("S001", "甲", "乙")], ready=["S001"])
    page = tmp_path / "S001_web.html"
    page.write_text('<audio id="player" preload="auto" src="/gradio_api/file=x.m4a"></audio>', encoding="utf-8")
    monkeypatch.setattr(colab_app, "build_sheet", lambda song_id, data_dir: str(page))
    frame = html.unescape(colab_app.sheet_frame("S001", data, "https://a.example"))
    assert 'src="https://a.example/gradio_api/file=' in frame
    assert 'src="/gradio_api/file=' not in frame
    assert frame.startswith("<iframe")


def test_沒譜面資料時回提示(tmp_path):
    data = make_library(tmp_path, [("S001", "甲", "乙")])
    assert "尚未處理" in colab_app.sheet_frame("S001", data)


def test_沒勾權利不能送出():
    with pytest.raises(ValueError, match="我有權使用"):
        colab_app.check_upload("/x/a.mp3", "歌", False)


def test_沒音檔不能送出():
    with pytest.raises(ValueError, match="請選擇音檔"):
        colab_app.check_upload(None, "歌", True)


def test_歌名空白用檔名():
    assert colab_app.check_upload("/x/我的歌.mp3", "   ", True) == "我的歌"


def test_處理成功回傳編號與完成訊息(monkeypatch):
    calls = {}
    monkeypatch.setattr(colab_app, "add_song", lambda path, title, artist, data_dir: calls.update(add=(path, title, artist, data_dir)) or "S009")

    def fake_process(song_id, lyrics, model_size, method, progress):
        calls["process"] = (song_id, lyrics, model_size, method, progress)
        return "path", []

    monkeypatch.setattr(colab_app, "process_song", fake_process)
    song_id, message = colab_app.add_and_process("/x/a.mp3", "歌", "手", "詞", "small", "deep", True, "/d", progress="P")
    assert song_id == "S009" and "完成" in message
    assert calls["add"] == ("/x/a.mp3", "歌", "手", "/d")
    assert calls["process"] == ("S009", "詞", "small", "deep", "P")


def test_處理失敗歌仍保留並提示重試(monkeypatch):
    added = []
    monkeypatch.setattr(colab_app, "add_song", lambda *args: added.append(args) or "S009")

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(colab_app, "process_song", boom)
    song_id, message = colab_app.add_and_process("/x/a.mp3", "歌", "", "", "small", "deep", True, "/d")
    assert song_id == "S009" and "boom" in message and "可重試" in message
    assert len(added) == 1


def test_權杖優先用密鑰():
    assert colab_app.read_ngrok_token(lambda key: "from-secret", {"NGROK_TOKEN": "from-env"}) == "from-secret"


def test_密鑰取不到改用環境變數():
    def broken(key):
        raise RuntimeError("沒有密鑰")

    assert colab_app.read_ngrok_token(broken, {"NGROK_TOKEN": "from-env"}) == "from-env"


def test_兩邊都沒有時報錯且不含權杖():
    with pytest.raises(RuntimeError) as info:
        colab_app.read_ngrok_token(lambda key: None, {"NGROK_TOKEN": "", "OTHER": "secret-value"})
    assert "密鑰" in str(info.value) and "secret-value" not in str(info.value)


def test_start_ngrok_先關舊通道再開新的(monkeypatch):
    import sys
    import types

    events = []
    fake = types.ModuleType("pyngrok")
    fake_ngrok = types.SimpleNamespace(
        set_auth_token=lambda token: events.append(("token", token)),
        kill=lambda: events.append(("kill",)),
        connect=lambda port, **kwargs: events.append(("connect", port, kwargs)) or types.SimpleNamespace(public_url="https://new.example"),
    )
    fake.conf = types.SimpleNamespace(get_default=lambda: types.SimpleNamespace(auth_token=None))
    fake.ngrok = fake_ngrok
    monkeypatch.setitem(sys.modules, "pyngrok", fake)
    url = colab_app.start_ngrok(7860, "me.ngrok-free.app", "TOKEN")
    assert url == "https://new.example"
    names = [e[0] for e in events]
    assert names.index("kill") < names.index("connect")
    assert ("connect", 7860, {"url": "https://me.ngrok-free.app"}) in events


def test_launch_拒絕不認得的模式(tmp_path):
    with pytest.raises(ValueError, match="LINK_MODE"):
        colab_app.launch(str(tmp_path), link_mode="nope")


def test_launch_ngrok讀不到權杖時在啟動前報錯(tmp_path, monkeypatch):
    def no_token(*args, **kwargs):
        raise RuntimeError("找不到 ngrok 權杖")

    def must_not_build(*args, **kwargs):
        raise AssertionError("不該走到建立介面")

    monkeypatch.setattr(colab_app, "read_ngrok_token", no_token)
    monkeypatch.setattr(colab_app, "build_app", must_not_build)
    with pytest.raises(RuntimeError, match="權杖"):
        colab_app.launch(str(tmp_path), link_mode="ngrok")


def test_launch_資料夾與辨識流程不一致時報錯(tmp_path, monkeypatch):
    from genpu.core import pipeline
    monkeypatch.setattr(pipeline, "DATA_DIR", "/somewhere/else")
    with pytest.raises(RuntimeError, match="SONG_DATA_DIR"):
        colab_app.launch(str(tmp_path), link_mode="none")


def test_權杖前後空白會被去掉():
    assert colab_app.read_ngrok_token(lambda key: "  tok\n", {}) == "tok"
    assert colab_app.read_ngrok_token(lambda key: None, {"NGROK_TOKEN": " env-tok \n"}) == "env-tok"


def test_ngrok啟動失敗時關掉已開的網頁(tmp_path, monkeypatch):
    from genpu.core import pipeline
    import types

    closed = []
    fake_demo = types.SimpleNamespace(launch=lambda **kw: (None, "http://127.0.0.1:7860/", None),
                                      server_port=7860, close=lambda: closed.append(True))
    monkeypatch.setattr(pipeline, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(colab_app, "read_ngrok_token", lambda *a, **k: "tok")
    monkeypatch.setattr(colab_app, "build_app", lambda *a, **k: fake_demo)
    monkeypatch.setattr(colab_app, "stop_ngrok", lambda: None)

    def fail(*args, **kwargs):
        raise RuntimeError("ngrok 拒絕")

    monkeypatch.setattr(colab_app, "start_ngrok", fail)
    with pytest.raises(RuntimeError, match="ngrok 拒絕"):
        colab_app.launch(str(tmp_path), "ngrok")
    assert closed == [True]
    assert colab_app._running["demo"] is None


def test_start_ngrok把權杖設進pyngrok預設設定後才開通道(monkeypatch):
    import sys
    import types

    default_conf = types.SimpleNamespace(auth_token=None)
    seen = {}
    fake = types.ModuleType("pyngrok")
    fake.conf = types.SimpleNamespace(get_default=lambda: default_conf)
    fake.ngrok = types.SimpleNamespace(
        set_auth_token=lambda token: None,
        kill=lambda: None,
        connect=lambda port, **kwargs: seen.update(token=default_conf.auth_token) or types.SimpleNamespace(public_url="https://x"),
    )
    monkeypatch.setitem(sys.modules, "pyngrok", fake)
    colab_app.start_ngrok(7860, "", "TOKEN")
    assert seen["token"] == "TOKEN"


def test_start_ngrok設定檔已有權杖時也能啟動(monkeypatch):
    import sys
    import types

    def already_set(token):
        raise RuntimeError("Authtoken already set in configuration file")

    default_conf = types.SimpleNamespace(auth_token=None)
    fake = types.ModuleType("pyngrok")
    fake.conf = types.SimpleNamespace(get_default=lambda: default_conf)
    fake.ngrok = types.SimpleNamespace(
        set_auth_token=already_set,
        kill=lambda: None,
        connect=lambda port, **kwargs: types.SimpleNamespace(public_url="https://x"),
    )
    monkeypatch.setitem(sys.modules, "pyngrok", fake)
    assert colab_app.start_ngrok(7860, "", "TOKEN") == "https://x"


def test_start_ngrok第一次呼叫pyngrok前權杖已寫進設定檔(monkeypatch):
    import sys
    import types

    default_conf = types.SimpleNamespace(auth_token=None)
    events = []
    fake = types.ModuleType("pyngrok")
    fake.conf = types.SimpleNamespace(get_default=lambda: default_conf)

    def kill():
        events.append(("kill", default_conf.auth_token))

    fake.ngrok = types.SimpleNamespace(
        set_auth_token=lambda token: events.append(("set_auth_token", token)),
        kill=kill,
        connect=lambda port, **kwargs: events.append(("connect", default_conf.auth_token)) or types.SimpleNamespace(public_url="https://x"),
    )
    monkeypatch.setitem(sys.modules, "pyngrok", fake)
    colab_app.start_ngrok(7860, "", "TOKEN")
    assert events[0] == ("set_auth_token", "TOKEN")
    assert all(token == "TOKEN" for name, token in events if name != "set_auth_token")


def test_stop_ngrok不會為了關通道去啟動ngrok程序(monkeypatch):
    import sys
    import types

    def never(*args, **kwargs):
        raise AssertionError("關通道不該啟動 ngrok 程序（get_tunnels／connect 會在權杖還沒設好時啟動它）")

    calls = []
    fake = types.ModuleType("pyngrok")
    fake.ngrok = types.SimpleNamespace(get_tunnels=never, connect=never, kill=lambda: calls.append("kill"))
    monkeypatch.setitem(sys.modules, "pyngrok", fake)
    colab_app.stop_ngrok()
    assert calls == ["kill"]


def test_start_ngrok網域帶了https前綴也只用一次(monkeypatch):
    import sys
    import types

    seen = {}
    fake = types.ModuleType("pyngrok")
    fake.conf = types.SimpleNamespace(get_default=lambda: types.SimpleNamespace(auth_token=None))
    fake.ngrok = types.SimpleNamespace(
        set_auth_token=lambda token: None,
        kill=lambda: None,
        connect=lambda port, **kwargs: seen.update(kwargs) or types.SimpleNamespace(public_url="https://x"),
    )
    monkeypatch.setitem(sys.modules, "pyngrok", fake)
    colab_app.start_ngrok(7860, "https://me.ngrok-free.app/", "TOKEN")
    assert seen == {"url": "https://me.ngrok-free.app"}


def test_曲庫下拉選項格式與關鍵字過濾(tmp_path):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹"), ("S002", "晴天", "周杰倫")], ready=["S001"])
    choices = colab_app.library_choices(data)
    assert [sid for _, sid in choices] == ["S001", "S002"]
    assert "S001" in choices[0][0] and "小手拉大手" in choices[0][0] and "梁靜茹" in choices[0][0]
    assert "尚未處理" in choices[1][0]
    filtered = colab_app.library_choices(data, "周杰倫")
    assert [sid for _, sid in filtered] == ["S002"]


def test_產出手機PDF並使用快取(tmp_path, monkeypatch):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹")], ready=["S001"])
    calls = []

    def fake_pdf(song_id, data_dir, out_path):
        calls.append((song_id, out_path))
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(b"%PDF-1.4\n")
        return out_path

    monkeypatch.setattr(colab_app, "build_song_pdf", fake_pdf)
    monkeypatch.setattr(colab_app, "is_fresh", lambda path, sid, d: os.path.exists(path))
    first = colab_app.song_pdf_path("S001", data)
    second = colab_app.song_pdf_path("S001", data)
    assert first == second
    assert first.endswith("S001_小手拉大手.pdf")
    assert os.path.exists(first)
    assert len(calls) == 1


def test_PDF檔名清理非法字元(tmp_path, monkeypatch):
    data = make_library(tmp_path, [("S001", "A/B:歌*名?", "歌手")], ready=["S001"])

    def fake_pdf(song_id, data_dir, out_path):
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(b"%PDF")
        return out_path

    monkeypatch.setattr(colab_app, "build_song_pdf", fake_pdf)
    path = colab_app.song_pdf_path("S001", data)
    name = os.path.basename(path)
    assert "/" not in name and ":" not in name and "*" not in name and "?" not in name
    assert name.startswith("S001_") and name.endswith(".pdf")


def test_未處理歌曲不產出PDF與互動譜網址(tmp_path):
    data = make_library(tmp_path, [("S001", "新歌", "某人")])
    assert colab_app.song_pdf_path("S001", data) is None
    assert colab_app.sheet_page_url("S001", data, "https://a.example") == ""
    assert "尚未處理" in colab_app.song_actions_html("S001", data, "https://a.example")


def test_互動譜新分頁網址含正確前綴與編碼(tmp_path, monkeypatch):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹")], ready=["S001"])
    page = tmp_path / "sheets" / "S001_web.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(colab_app, "build_sheet", lambda song_id, data_dir: str(page))
    url_full = colab_app.sheet_page_url("S001", data, "https://a.example/")
    assert url_full.startswith("https://a.example/gradio_api/file=")
    assert url_full.endswith("S001_web.html")
    url_rel = colab_app.sheet_page_url("S001", data, "")
    assert url_rel.startswith("/gradio_api/file=")


def test_歌曲操作區包含互動譜新分頁按鈕與PDF預覽連結(tmp_path, monkeypatch):
    data = make_library(tmp_path, [("S001", "小手拉大手", "梁靜茹")], ready=["S001"])
    page = tmp_path / "sheets" / "S001_web.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text("<html></html>", encoding="utf-8")
    pdf = tmp_path / "pdf" / "S001_小手拉大手.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(colab_app, "build_sheet", lambda song_id, data_dir: str(page))
    monkeypatch.setattr(colab_app, "song_pdf_path", lambda song_id, data_dir: str(pdf))

    empty_html = colab_app.song_actions_html(None, data, "https://a.example")
    assert "選擇" in empty_html

    card = colab_app.song_actions_html("S001", data, "https://a.example")
    assert "小手拉大手" in card and "梁靜茹" in card
    assert 'target="_blank"' in card
    assert "https://a.example/gradio_api/file=" in card
    assert "互動譜" in card and "PDF" in card


def test_深色模式字體對比使用Gradio主題變數():
    style = colab_app.APP_STYLE
    assert "--block-background-fill" in style
    assert "--body-text-color" in style
    assert "background:#fff" not in style
    assert "background:#f9fafb" not in style
