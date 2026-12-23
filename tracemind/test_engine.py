import pytest, engine

def test_healthy():
    assert engine.detect(engine.generate()) == {}

@pytest.mark.parametrize("fault,root", engine.FAULTS.items())
def test_root_cause(fault, root):
    assert engine.rank(engine.detect(engine.generate(fault)))[0]["service"] == root
