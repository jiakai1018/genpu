from worker.store import SupabaseStore


class Query:
    def __init__(self, log, name, data):
        self.log, self.name, self.data, self.op = log, name, data, None

    def select(self, *a):
        self.op = ("select",)
        return self

    def update(self, values):
        self.op = ("update", values)
        return self

    def eq(self, *a):
        return self

    def single(self):
        return self

    def execute(self):
        self.log.append((self.name,) + self.op)
        return type("R", (), {"data": self.data if self.op[0] == "select" else None})()


class Client:
    def __init__(self, sheet):
        self.log, self.sheet = [], sheet

    def table(self, name):
        return Query(self.log, name, {"sheet": self.sheet})


def make(sheet):
    store = SupabaseStore.__new__(SupabaseStore)
    store.client = Client(sheet)
    return store


def song_updates(store):
    return [op[2] for op in store.client.log if op[0] == "songs" and op[1] == "update"]


def test_fail_non_new_with_sheet_restores_done():
    store = make({"rows": []})
    store.fail({"id": 1, "song_id": "s", "kind": "rechord"}, "訊息")
    assert song_updates(store) == [{"status": "done"}]
    assert ("jobs", "update", {"status": "failed", "error": "訊息", "finished_at": store.client.log[0][2]["finished_at"]}) in store.client.log


def test_fail_non_new_without_sheet_marks_failed():
    store = make(None)
    store.fail({"id": 1, "song_id": "s", "kind": "realign"}, "訊息")
    assert song_updates(store) == [{"status": "failed", "error": "訊息"}]


def test_fail_new_with_sheet_restores_done():
    """new 工作在 finish 半成功（譜已寫入）後失敗：有譜的歌不能被標成 failed。"""
    store = make({"rows": []})
    store.fail({"id": 1, "song_id": "s", "kind": "new"}, "訊息")
    assert song_updates(store) == [{"status": "done"}]


def test_fail_new_without_sheet_marks_failed():
    store = make(None)
    store.fail({"id": 1, "song_id": "s", "kind": "new"}, "訊息")
    assert song_updates(store) == [{"status": "failed", "error": "訊息"}]
