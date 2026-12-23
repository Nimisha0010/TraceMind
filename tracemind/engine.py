import random
import networkx as nx
import numpy as np
from sklearn.ensemble import IsolationForest

# caller -> callee
G = nx.DiGraph([("gateway","auth"),("gateway","order"),("order","payment"),("order","inventory"),
    ("order","notification"),("payment","postgres"),("inventory","postgres"),("auth","redis")])
FAULTS = {"connection_leak":"postgres","cache_outage":"redis","slow_payment":"payment"}
KEYS = ("latency_ms","error_rate","saturation")

def point(rng, severity=0.0, root=False):
    return {"latency_ms": max(0,rng.gauss(50,2))*(1+4*severity),
            "error_rate": max(0,rng.gauss(.005,.001))+.15*severity,
            "saturation": .97+rng.gauss(0,.005) if root else rng.gauss(.5,.02)}

def generate(fault=None, seed=7):
    rng, data = random.Random(seed), {s: [] for s in G}
    root = FAULTS.get(fault)
    for t in range(60):
        for s in G:
            sev, is_root = 0, False
            if root and nx.has_path(G,s,root):
                d = nx.shortest_path_length(G,s,root)
                if t >= 30+2*d:
                    sev, is_root = .7**d, d==0
            data[s].append(point(rng,sev,is_root))
    return data

def detect(data, train=25):
    found = {}
    for s, rows in data.items():
        if len(rows) <= train: continue
        X = np.array([[r[k] for k in KEYS] for r in rows])
        mu, sd = X[:train].mean(0), X[:train].std(0)+1e-6
        z = np.abs((X-mu)/sd).max(1)
        model = IsolationForest(random_state=0).fit(X[:train])
        flag = (z>5) | ((z>3) & (model.predict(X)==-1))
        # still anomalous now: last three points
        if not flag[-3:].all(): continue
        onset = len(flag)-1
        while onset>train and flag[onset-1]: onset -= 1
        found[s] = {"onset":onset, "z":round(float(z[-1]),1),
                    "saturation":float(X[-3:,2].mean()), "rise":float(X[-3:,2].mean()-mu[2])}
    return found

def rank(found):
    """Heuristic score, not a probability."""
    if not found: return []
    first = min(a["onset"] for a in found.values())
    spread = max(a["onset"] for a in found.values())-first+1
    out = []
    for c, a in found.items():
        T = 1-(a["onset"]-first)/spread
        D = sum(nx.has_path(G,s,c) for s in found)/len(found)
        E = min(1,max(0,a["rise"]*2))
        out.append({"service":c,"score":round(.35*T+.35*D+.3*E,3),
            "evidence":{"started_at_tick":a["onset"],"explains_share":round(D,2),
                        "saturation_rise":round(a["rise"],2),"z_score":a["z"]}})
    return sorted(out,key=lambda h:-h["score"])

def blast_radius(service):
    return sorted(nx.ancestors(G,service))

def simulate(utilisation, factor, mu=100.0):
    """M/M/1: W = 1/(mu - lambda). Valid only when lambda < capacity."""
    lam = utilisation*mu
    if lam >= mu*factor: return {"stable":False}
    before = 1000/(mu-lam) if lam<mu else None
    after = 1000/(mu*factor-lam)
    return {"stable":True,"before_ms":before and round(before,1),"after_ms":round(after,1),
            "assumption":f"Single queue, capacity {mu:.0f} req/s scaled by {factor}"}
