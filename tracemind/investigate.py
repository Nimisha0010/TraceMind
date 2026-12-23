"""Rule-based investigation. No LLM; every statement comes from measured values."""
import engine

FORBIDDEN = [("gateway","postgres"),("gateway","redis")]

def architecture_violations(edges=None):
    edges = set(edges if edges is not None else engine.G.edges)
    return [f"{a} must not call {b} directly" for a,b in FORBIDDEN if (a,b) in edges]

def investigate(found):
    hyps = engine.rank(found)
    if not hyps: return {"status":"abstained","reason":"No current anomalies"}
    top = hyps[0]
    s = top["service"]
    support = [f"{s} became anomalous at tick {top['evidence']['started_at_tick']}",
        f"It can explain {top['evidence']['explains_share']:.0%} of anomalous services"]
    against = [f"{x} is anomalous but has no dependency path to {s}"
        for x in found if not engine.nx.has_path(engine.G,x,s)]
    if top["evidence"]["saturation_rise"] < .1:
        against.append(f"{s} shows no clear saturation rise")
    margin = top["score"]-(hyps[1]["score"] if len(hyps)>1 else 0)
    return {"status":"inconclusive" if margin<.1 or against else "supported",
        "suspect":s,"supporting":support,"contradicting":against,
        "limitation":"Correlation and topology only; not validated by intervention"}
