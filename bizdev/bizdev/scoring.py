from . import config

def score(business, signals):
    """Regelbasierter Lead-Score 0-100 aus bestaetigten Signalen (Gewichte in businesses.json)."""
    w = config.businesses()["businesses"][business]["signals"]
    unknown = [s for s in signals if s not in w]
    s = min(100, sum(w[x] for x in set(signals) if x in w))
    return s, unknown

def priority(s):
    return "A" if s >= 80 else "B" if s >= 60 else "C"
