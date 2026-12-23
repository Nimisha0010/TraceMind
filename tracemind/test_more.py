import engine, store, investigate

def test_investigation():
    r = investigate.investigate(engine.detect(engine.generate("connection_leak")))
    assert (r["suspect"], r["status"]) == ("postgres","supported")

def test_abstains():
    assert investigate.investigate({})["status"] == "abstained"

def test_architecture():
    assert investigate.architecture_violations() == []
    assert investigate.architecture_violations([("gateway","postgres")])

def test_incident_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACEMIND_DB", str(tmp_path/"t.db"))
    store.open_incident("redis"); store.open_incident("redis")
    assert len(store.incidents()) == 1
    store.resolve("redis")
    assert store.incidents()[0]["status"] == "resolved"
