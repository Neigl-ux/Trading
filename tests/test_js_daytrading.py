"""app/day-calc.js rechnet Stückzahl, Hebel und Risiko genau wie der Server."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from tradingagent.daytrading import config
from tradingagent.daytrading.risiko import groesse

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
def test_app_und_server_rechnen_gleich():
    cfg, g, faelle, soll = config.load(), np.random.default_rng(5), [], []
    for _ in range(300):
        kl = cfg.klassen[g.choice(list(cfg.klassen))]
        e, s = float(g.uniform(.1, 60000)), int(g.choice([1, -1]))
        d = e * float(g.uniform(.0003, .04))
        a = dict(entry=e, stop=e - s * d, ziele=[e + s * d, e + 2 * s * d], anteile=[.5, .5])
        kap, r, fx = float(g.uniform(200, 50000)), float(g.uniform(.1, 1)), float(g.choice([1, .93]))
        x = groesse(**a, klasse=kl, kapital=kap, risiko_prozent=r, max_kapital_prozent=33, eur_je_einheit=fx)
        faelle.append({**a, "klasse": kl, "kapital": kap, "risikoProzent": r, "maxKapitalProzent": 33, "eurJeEinheit": fx})
        soll.append([x.menge, x.wert_eur, x.kapital_eur, x.hebel, x.risiko_eur, x.kosten_eur, *x.gewinne_eur, x.gewinn_plan_eur])
    js = f"import {{groesse}} from '{(ROOT / 'app/day-calc.js').as_uri()}'; const f={json.dumps(faelle)}; console.log(JSON.stringify(f.map(x=>{{const g=groesse(x);return [g.menge,g.wert,g.kapital,g.hebel,g.risiko,g.kosten,...g.gewinne,g.gewinnPlan]}})))"
    ist = json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)
    np.testing.assert_allclose(np.array(ist), np.array(soll), rtol=1e-6, atol=1e-6)
