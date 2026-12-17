from test_support import *
from mission09 import *
B={}
for repo,slug,symbol in [('engineering','system-modeling','simulate_discrete_first_order'),('robotics','virtual-robot-simulation','run_grid_simulation'),('energy','energy-storage','simulate_abstract_storage'),('physics','simple-pendulum','simulate_verlet_energy_drift')]:
    B[symbol]=anchor(repo,slug)[symbol]
def check(c):
    i=c['input'];e=c.get('expected',c.get('expected_error'));case=c['id'];a=c.get('abs_tol') or 0;r=c.get('rel_tol') or 0
    if case=='AC-SIM-008':
        values=[run(i['run_spec'],B) for _ in range(i['replay_count'])]
        for v in values:
            assert v['status']=='ok',v
            assert v['provenance']['run_spec_sha256']==e['expected_run_spec_sha256']
        for k in ('status','summary','trace','invariants'):assert values[0][k]==values[1][k]
        assert values[0]['diagnostics']['steps_executed']==values[1]['diagnostics']['steps_executed']
        return
    if case=='AC-SIM-009':
        for raw in (i['raw_json_fragment'],{'x':float('nan')}):subset(run(raw,B),e)
        return
    actual=run(i,B)
    expected=dict(e)
    if 'invariant_properties' in expected:
        expected.pop('invariant_properties')
        assert 0<=actual['summary']['final_rel_dE']<=actual['summary']['max_rel_dE']<1e-5
    if case=='AC-SIM-015':
        keys=expected['provenance'].pop('environment_required_keys')
        assert set(keys)<=actual['provenance']['environment'].keys()
    subset(actual,expected,a,r)
class Acceptance(unittest.TestCase):pass
install(Acceptance,check)
