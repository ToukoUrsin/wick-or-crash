"""Integer twin of WickOrCrash.features() + Model.score(). Same integer math as the
Solidity code (division truncates toward zero), so the scores match bit for bit."""
import json, numpy as np

M6 = 10**6
NF = 10

def tdiv(a, b):
    """Solidity int division: truncate toward zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q

def features(close, stop, c1, c6, c12, min12, qv, evS, evF, eaS, eaF, bars_in_zone):
    return [
        tdiv((close - stop) * M6, stop),
        tdiv((close - c1) * M6, c1),
        tdiv((close - c6) * M6, c6),
        tdiv((close - c12) * M6, c12),
        tdiv((close - min12) * M6, min12),
        tdiv(qv * M6, evS) if evS > 0 else M6,
        tdiv(evF * M6, evS) if evS > 0 else M6,
        tdiv(eaF * M6, eaS) if eaS > 0 else M6,
        tdiv(bars_in_zone * M6, 12),
        eaS,
    ]

class IntModel:
    def __init__(self, path):
        m = json.load(open(path))
        self.MU = [round(x * M6) for x in m["mu"]]
        self.SD = [max(1, round(x * M6)) for x in m["sd"]]
        self.CLIP = round(m["clip"] * M6)
        self.W1 = [[round(w * M6) for w in row] for row in m["W1"]]   # [in][hid]
        self.B1 = [round(b * M6) for b in m["b1"]]
        self.W2 = [round(w * M6) for w in m["W2"]]
        self.B2 = round(m["b2"] * M6)
        self.TH = round(m["threshold"] * M6)
        self.H = len(self.B1)

    def score(self, f):
        z = []
        for i in range(NF):
            v = tdiv((f[i] - self.MU[i]) * M6, self.SD[i])
            z.append(max(-self.CLIP, min(self.CLIP, v)))
        s = 0
        for j in range(self.H):
            a = sum(self.W1[i][j] * z[i] for i in range(NF))
            h = tdiv(a, M6) + self.B1[j]
            if h > 0:
                s += self.W2[j] * h
        return tdiv(s, M6) + self.B2

    def score_np(self, F):
        """Vectorised version for evaluation; F int64 array [n, 10]."""
        F = F.astype(object)  # exact big-int math
        MU = np.array(self.MU, dtype=object); SD = np.array(self.SD, dtype=object)
        num = (F - MU) * M6
        z = np.vectorize(tdiv, otypes=[object])(num, SD)
        z = np.minimum(np.maximum(z, -self.CLIP), self.CLIP)
        W1 = np.array(self.W1, dtype=object)
        a = z.dot(W1)
        h = np.vectorize(tdiv, otypes=[object])(a, M6) + np.array(self.B1, dtype=object)
        h = np.where(h > 0, h, 0)
        s = h.dot(np.array(self.W2, dtype=object))
        return (np.vectorize(tdiv, otypes=[object])(s, M6) + self.B2).astype(np.int64)
