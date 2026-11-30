from common import ROOT,np,dump_load,write_json,sha
import json,chess
from fractions import Fraction
inv=json.loads((ROOT/'inventory.json').read_text());metrics={}
original=json.loads((ROOT.parent/'shrink/structure.json').read_text())
for name in ('neon','fable','astra'):
 d=inv[name];d['other_retained_bits']=original[name]['materialized_before']['raw_tensor_bytes']*8-d['dense_bits']
 d['total_dense_bits']=d['dense_bits']+d['other_retained_bits'];d['total_sparse_bits']=d['sparse_bits']+d['other_retained_bits'];d['total_csd_budget_bits']=d['csd_bits']+d['other_retained_bits']
 d['native_unit_percent']=100*d['native_unit']/d['nonzero']
write_json(ROOT/'inventory.json',inv)
# No further Astra execution; record the untouched fallback.
for net in ('neon','fable'):
 rows=inv[net]['tensors'];ints=[x for x in rows if not x['dtype'].startswith('float')];fl=[x for x in rows if x['dtype'].startswith('float')]
 ic=sum(x['nonzero'] for x in ints);fc=sum(x['nonzero'] for x in fl);edges=sum(x['csd_edges'] for x in ints)
 if net=='fable':
  t,_=dump_load('fable');phase=t['phaseW'];extra=int(np.count_nonzero(phase));ic+=extra
  # Phase coefficients are [0,1,1,2,4,0], already single-shift edges.
  assert all(abs(int(v)) in (0,1,2,4) for v in phase);edges+=extra
 o=json.loads((ROOT/f'operations-{net}.json').read_text())
 assert o.get('status')=='PASS' and o.get('positions')==77723, 'Full verified operation profile required'
 full=o['full_position_plus_eval'];ev=o['eval_only'];v=lambda key:full[key]['mean']
 routes=json.loads((ROOT/f'{net}-fixed-routes.json').read_text())
 metrics[net]=dict(integer_connections=ic,retained_float_connections=fc,binary_connection_percent=100*ic/(ic+fc),expanded_integer_edges=edges,
     binary_weight_product_percent=100*v('integer_weight_products')/(v('integer_weight_products')+v('retained_weight_products')),
     binary_weighted_contribution_percent=100*(v('integer_weight_products')+v('integer_weight_additions'))/(v('integer_weight_products')+v('integer_weight_additions')+v('retained_weight_products')),
     operations=o,route_dictionary_edges=routes['edge_count'],route_dictionary_bits=16*routes['edge_count']+128*routes['route_count'],
     source_engine_hash=sha(ROOT/'reduced'/net/'engine'))
 # Every original integer coefficient is a selector; keeping its dtype makes
 # the actual retained-data budget explicit (no claimed parameter compression).
 before=inv[net]['total_dense_bits'];metrics[net]['materialized_before_bits']=before;metrics[net]['retained_selector_plus_dictionary_bits']=before+metrics[net]['route_dictionary_bits']
 # A fully expanded sparse binary edge record needs original uint32 coordinate,
 # 1 sign bit and a uint8 shift, plus unchanged biases/float/routing data.
 int_dense=sum(x['dense_bits'] for x in ints)
 if net=='fable':int_dense+=phase.nbytes*8
 metrics[net]['expanded_edge_record_bits']=before-int_dense+edges*41
 # Integer products have small operands. Check a conservative single-path bound.
 bound=2*max(abs(x) for x in routes['route_values'])*32768
 assert bound<2**63
 metrics[net]['maximum_conservative_path_sum']=bound
n=dict(np.load(ROOT/'baseline/neon/weights.npz'));ptr=n['l2_ptr'];ray=n['l2_ray'];degree=np.array([np.count_nonzero(ray[ptr[i]:ptr[i+1]]) for i in range(768)])
counts=[]
for fen in (ROOT/'positions-large.fen').read_text().splitlines():
 b=chess.Board(fen);c=0
 for sq,p in b.piece_map().items():c+=int(degree[((0 if p.color else 6)+p.piece_type-1)*64+sq])
 counts.append(c)
metrics['neon']['bilinear_l2_active_terms']=dict(mean=sum(counts)/len(counts),min=min(counts),max=max(counts),all_stored_nonconstant_terms=int(np.count_nonzero(ray)),note='Logical piece-presence times ray-gate products for occupied source features. Existing bitboard/LUT implementation retained; these are not scalar MUL instructions.')
metrics['astra']=dict(status='FULL PRECISION FALLBACK; NO FURTHER RUN',counterexample=json.loads((ROOT/'MISMATCH.json').read_text()),eval_only_source_weight_products=8,eval_only_source_activation_products=0,converted_connection_percent=0)
write_json(ROOT/'final-accounting.json',metrics)
for k in ('neon','fable'):print(k,{x:metrics[k][x] for x in ('integer_connections','retained_float_connections','binary_connection_percent','expanded_integer_edges','binary_weight_product_percent','binary_weighted_contribution_percent','materialized_before_bits','retained_selector_plus_dictionary_bits','expanded_edge_record_bits')})
print(metrics['neon']['bilinear_l2_active_terms'])
