"""Bounded deterministic simulation adapter; trusted bindings supplied by host."""
from support import *
import copy,platform,sys,time,uuid
from resource_worker import bounded_call

# These are exact approved model identities, not dynamic import instructions.
PINS={
 'simulate_discrete_first_order':('engineering','61f838a349dd2790f669644f6f86080a7750f0d3','concepts/system-modeling/examples.py','engineering.fundamentals.system-modeling','azworx.adapter.engineering.discrete_first_order.v0.1',5000,'input_sequence'),
 'run_grid_simulation':('robotics','0a743fa32c700e8148338225b2bcb9d3cd883450','concepts/virtual-robot-simulation/examples.py','robotics.fundamentals.virtual-robot-simulation','azworx.adapter.robotics.virtual_grid.v0.1',500,'event_action_sequence'),
 'simulate_abstract_storage':('energy','3ede707d434ad20d07630f216fbe8759fc2d67ea','concepts/energy-storage/examples.py','energy.fundamentals.energy-storage','azworx.adapter.energy.abstract_storage.v0.1',10000,'input_sequence'),
 'simulate_verlet_energy_drift':('physics','bd667b13729a9453057008b7325aedb71e62f21d','concepts/simple-pendulum/examples.py','physics.oscillations.simple-pendulum','azworx.adapter.physics.simple_pendulum_verlet.v0.1',100000,'fixed_dt'),
}
def failure(status,code):return {'status':status,'code':code,'error':{'code':code}}
def materialize(spec):
    s=copy.deepcopy(spec);t=s['time_or_step']
    if 'inputs_generator_spec' in t:
        g=t.pop('inputs_generator_spec');n=g['length']
        require(type(n) is int and 0<=n<=100000,'INVALID_RUN_SPEC')
        require(n<=s['limits']['max_steps'],'STEP_LIMIT_EXCEEDED')
        require('inputs' not in t,'INVALID_RUN_SPEC')
        t['inputs']=[g['fill_value']]*n
    return s
def run(raw,bindings):
    start=time.monotonic()
    try:
        spec=strict_load(raw) if isinstance(raw,(str,bytes)) else copy.deepcopy(finite(raw))
        spec=materialize(spec);schema_validate(spec)
        model=spec['model'];sym=model['symbol'];pin=PINS.get(sym)
        require(pin is not None,'INVALID_RUN_SPEC')
        require(tuple(model[k] for k in ('repository','revision','path','concept_id','adapter_id'))==pin[:5],'INVALID_RUN_SPEC')
        require(sym in bindings,'ADAPTER_UNAVAILABLE')
        st=spec['initial_state'];p=spec['parameters'];t=spec['time_or_step'];lim=spec['limits'];out=spec['output']
        require(spec['seed'] is None,'INVALID_RUN_SPEC')
        require(t['mode']==pin[6],'INVALID_RUN_SPEC')
        n=t['n_steps'] if t['mode']=='fixed_dt' else len(t.get('inputs',t.get('actions',[])))
        require(n<=min(pin[5],lim['max_steps']),'STEP_LIMIT_EXCEEDED')
        require(n>0 or sym=='run_grid_simulation','ZERO_STEP_UNSUPPORTED_BY_MODEL')
        require(out['sample_stride']==1,'INVALID_RUN_SPEC','sampling deferred')
        if out['mode']!='summary_only':
            require(n+1<=lim['max_trajectory_points'],'STEP_LIMIT_EXCEEDED')
            require(n+1<=lim['max_result_bytes'],'RESULT_SIZE_LIMIT_EXCEEDED')
        if sym=='simulate_discrete_first_order':
            kw={**p,**st,'inputs':t['inputs']}
        elif sym=='run_grid_simulation':
            kw={**p,'initial_state':[st['x'],st['y'],st['heading']],'actions':t['actions']}
        elif sym=='simulate_abstract_storage':
            kw={**p,**st,'step_commands_j':t['inputs']}
        else:
            require(st['omega_rad_s']==0,'DOMAIN_CONSTRAINT_VIOLATION')
            kw={'length_m':p['length_m'],'g':p['g_m_s2'],'theta0_rad':st['theta_rad'],'dt':t['dt'],'n_steps':n}
        try: result=bounded_call(bindings[sym],kw,timeout_s=lim["timeout_ms"]/1000-(time.monotonic()-start))
        except ContractError as exc:
            if exc.code=="NUMERICAL_OVERFLOW":return failure("numerical_error",exc.code)
            raise
        except (ValueError,TypeError,OverflowError) as e:
            if 'overflow' in str(e).lower() or isinstance(e,OverflowError):return failure('numerical_error','NUMERICAL_OVERFLOW')
            return failure('invalid_input','DOMAIN_CONSTRAINT_VIOLATION')
        finite(result)
        elapsed=(time.monotonic()-start)*1000
        require(elapsed<=lim['timeout_ms'],'TIME_LIMIT_EXCEEDED')
        inv=[];trace=None;summary={k:v for k,v in result.items() if not isinstance(v,list)}
        if sym=='simulate_discrete_first_order':
            data={k:result[k] for k in ('states','outputs')};summary.update(final_state=data['states'][-1],steps_executed=n);encoding='columnar'
        elif sym=='run_grid_simulation':
            data=result['trajectory'];summary['final_state']=result['final_state'];encoding='records'
            inv.append({'name':'grid_state_and_obstacle_invariants','kind':'boolean_invariant','value':result['invariants_held'],'unit':'1','threshold':True,'passed':result['invariants_held']})
        elif sym=='simulate_abstract_storage':
            data={'state_history_j':result['state_history_j']};encoding='columnar'
            inv.append({'name':'energy_balance_conservation','kind':'conservation_residual','value':result['conservation_residual_j'],'unit':'J','threshold':spec['tolerances']['abs_tol'],'passed':abs(result['conservation_residual_j'])<=spec['tolerances']['abs_tol']})
        else:
            data=None;encoding='columnar'
            thr=spec.get('domain_extensions',{}).get('energy_drift_threshold',1e-5)
            inv.append({'name':'symplectic_relative_energy_drift','kind':'conservation_residual','value':result['max_rel_dE'],'unit':'1','threshold':thr,'passed':result['max_rel_dE']<=thr})
        if data is not None and out['mode']!='summary_only':trace={'encoding':encoding,'point_count':n+1,'sample_stride':1,'truncated':False,'data':data}
        envelope={'contract_id':'simulation.run-result.v0.1','result_version':'0.1.0','run_id':str(uuid.uuid4()),'status':'ok','provenance':{'model':model,'run_spec_sha256':digest(canonical(spec)),'validation_level':'L0','license':'NOASSERTION','environment':{'python_version':platform.python_version(),'platform':platform.platform(),'ieee754_format':'binary64','deterministic_replay_scope':'same pinned model and environment'}},'units':spec['units'],'summary':summary if out['mode']!='trace_only' else None,'trace':trace,'invariants':inv,'diagnostics':{'steps_executed':n,'zero_step_executed':n==0,'seed_used':None,'result_bytes_utf8':0,'elapsed_ms':elapsed,'failed_step':None},'warnings':[],'error':None}
        for _ in range(4):envelope['diagnostics']['result_bytes_utf8']=len(canonical(envelope))
        require(len(canonical(envelope))<=lim['max_result_bytes'],'RESULT_SIZE_LIMIT_EXCEEDED')
        schema_validate(envelope)
        return envelope
    except ContractError as e:
        c=e.code
        if c=='SCHEMA_INVALID':c='INVALID_RUN_SPEC'
        return failure('limit_exceeded' if c.endswith('LIMIT_EXCEEDED') else 'invalid_input',c)
    except (TypeError,ValueError,KeyError,OverflowError):return failure('invalid_input','INVALID_RUN_SPEC')
