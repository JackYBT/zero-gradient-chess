"""Apply only statically justified reductions; never consult position scores."""
from __future__ import annotations

import shutil
import subprocess

from common import ROOT, dump_load, legal_upper, np, sparse_load, sparse_save, write_json


def canonical_fable(t: dict) -> dict:
    # Keep occupancy tying, and retain explicit addresses for every written edge.
    spec, occ = t['spec_entries'], t['occ_entries']
    out = dict(spec_address=(spec[:, 0] * 768 + spec[:, 1] * 64 + spec[:, 2]).astype('<u4'),
               spec_value=spec[:, 3].astype('<i2'),
               occ_address=(occ[:, 0] * 64 + occ[:, 1]).astype('<u4'),
               occ_value=occ[:, 2].astype('<i2'))
    for prefix in ('spec', 'occ'):
        order = np.argsort(out[prefix + '_address'], kind='stable')
        out[prefix + '_address'] = out[prefix + '_address'][order]
        out[prefix + '_value'] = out[prefix + '_value'][order]
    for key in ('nBias', 'outMg', 'outEg', 'outK', 'psqMg', 'psqEg', 'phaseW', 'tempo', 'l2Bias', 'l2Cap', 'l2Out'):
        out[key] = t[key]
    return out


def neon() -> dict:
    original = dict(np.load(ROOT / 'baseline/neon/weights.npz'))
    t = {k: v.copy() for k, v in original.items()}
    proof = {}
    for w, b in [('W1_psq', 'b1_psq'), ('W1_k', 'b1_k')]:
        rows = t[w].T if w == 'W1_psq' else t[w].transpose(0, 2, 1).reshape(-1, 768)
        upper = legal_upper(rows, t[b])
        dead = np.flatnonzero(upper <= 0)
        proof[w] = dict(bound_dead=dead.tolist(), upper=upper[dead].tolist(),
                        removed_nonzeros=int(np.count_nonzero(rows[dead]) + np.count_nonzero(t[b].ravel()[dead])))
        if w == 'W1_psq':
            t[w][:, dead] = 0
            t[b][dead] = 0
        else:
            for flat in dead:
                bucket, unit = divmod(int(flat), 48)
                t[w][bucket, :, unit] = 0
                t[b][bucket, unit] = 0
    # The king units 2..13 have a separate skip route into U; zero W_k_out
    # is NOT sufficient to call those units dead.
    proof['king_skip_caveat'] = 'W_k_out zeros 2..13 retained unless activation bound proves zero; U[34:46], U[47:59] consume them.'
    seen, merges = {}, []
    for j in range(518):
        key = (int(t['b1_ray'][j]), t['W1_ray'][:, j].tobytes())
        if key in seen:
            keep = seen[key]
            t['l2_ray'][t['l2_ray'] == j + 1] = keep + 1
            t['W1_ray'][:, j] = 0
            # Keep b=1 to preserve the existing loader's exact fast-path predicate.
            merges.append([keep, j])
        else:
            seen[key] = j
    proof['ray_merges'] = merges
    seen, merges = {}, []
    for j in range(512):
        key = (int(t['b1_pstruct'][j]), t['W1_pstruct'][:, j].tobytes())
        if key in seen:
            keep = seen[key]
            total = t['W_pstruct_out'][keep].astype(np.int64) + t['W_pstruct_out'][j]
            assert np.max(np.abs(total)) <= 32767
            t['W_pstruct_out'][keep] = total
            t['W_pstruct_out'][j] = 0
            t['W1_pstruct'][:, j] = 0
            t['b1_pstruct'][j] = 0
            merges.append([keep, j])
        else:
            seen[key] = j
    proof['pstruct_merges'] = merges
    # Equal integer affine rows can share one accumulator and fan its exact
    # value out at the original consumer positions. Do not combine float sums.
    seen, psq_alias = {}, []
    psq_live = legal_upper(t['W1_psq'].T, t['b1_psq']) > 0
    for j in np.flatnonzero(psq_live):
        key = (int(t['b1_psq'][j]), t['W1_psq'][:, j].tobytes())
        if key in seen:
            psq_alias.append([seen[key], int(j)])
            t['W1_psq'][:, j] = 0
            t['b1_psq'][j] = 0
        else:
            seen[key] = int(j)
    king_alias = []
    for bucket in range(32):
        seen = {}
        live = legal_upper(t['W1_k'][bucket].T, t['b1_k'][bucket]) > 0
        for j in np.flatnonzero(live):
            key = (int(t['b1_k'][bucket,j]), t['W1_k'][bucket,:,j].tobytes())
            if key in seen:
                king_alias.append([bucket,seen[key],int(j)])
                t['W1_k'][bucket,:,j] = 0
                t['b1_k'][bucket,j] = 0
            else:
                seen[key] = int(j)
    t['alias_psq'] = np.asarray(psq_alias,dtype='<i2')
    t['alias_king'] = np.asarray(king_alias,dtype='<i2')
    proof['psq_merges'] = psq_alias
    proof['king_merges'] = king_alias
    proof['w3a_dead_spatial_sites'] = 64
    # Its final 1x1-convolution row is identically zero and has no consumers.
    assert not np.any(t['W3a'][21]) and t['b3a'][21] == 0
    assert not np.any(t['W3b'][:,76])
    header=(ROOT/'baseline/neon/purenet_v21.hpp').read_text()
    edits=[
        ('    bool loaded = false;', '    bool loaded = false;\n    std::vector<int16_t> psq_alias, king_alias;'),
        ('            if      (name == "W_lin.npy")',
         '            if(name == "alias_psq.npy" || name == "alias_king.npy"){\n'
         '                if(payload_sz % 2) return false; auto& a=(name == "alias_psq.npy" ? psq_alias : king_alias);\n'
         '                a.resize(payload_sz/2); std::memcpy(a.data(),payload,payload_sz);\n'
         '            }\n            else if (name == "W_lin.npy")'),
        ('        for (int ch = 0; ch < C_PSQ; ++ch) {',
         '        for(size_t n=0;n<psq_alias.size();n+=2) pacc_sq[psq_alias[n+1]]=pacc_sq[psq_alias[n]];\n'
         '        for (int ch = 0; ch < C_PSQ; ++ch) {'),
        ('const int16_t acc_wk[H_K],', 'const int16_t acc_wk_raw[H_K],'),
        ('const int16_t acc_bk[H_K],', 'const int16_t acc_bk_raw[H_K],'),
        ('        uint64_t Z[C_Z_ALL];',
         '        int16_t acc_wk[H_K],acc_bk[H_K];\n'
         '        std::memcpy(acc_wk,acc_wk_raw,sizeof acc_wk); std::memcpy(acc_bk,acc_bk_raw,sizeof acc_bk);\n'
         '        int ks=__builtin_ctzll(bb[5]), bs=__builtin_ctzll(bb[11])^56;\n'
         '        int kw=(ks/8)*4+(((ks^(ks%8<4?7:0))&7)-4);\n'
         '        int kb=(bs/8)*4+(((bs^(bs%8<4?7:0))&7)-4);\n'
         '        for(size_t n=0;n<king_alias.size();n+=3){int bucket=king_alias[n],a=king_alias[n+1],b=king_alias[n+2];\n'
         '            if(bucket==kw)acc_wk[b]=acc_wk[a]; if(bucket==kb)acc_bk[b]=acc_bk[a];}\n'
         '        uint64_t Z[C_Z_ALL];')]
    for old,new in edits:
        assert header.count(old)==1,old
        header=header.replace(old,new)
    (ROOT/'reduced/neon/purenet_v21.hpp').write_text(header)
    # With clipped values <=64, all reordered integer output partial sums fit int32.
    proof['pstruct_abs_sum_bound'] = (64 * np.abs(t['W_pstruct_out'].astype(np.int64)).sum(axis=0)).tolist()
    assert max(proof['pstruct_abs_sum_bound']) < 2**31
    proof['h4_no_outgoing'] = np.flatnonzero(~np.any(t['W4_out'] != 0, axis=0)).tolist()
    routing = {k for k in t if k.startswith(('l2_', 'alias_'))}
    before = sparse_save(ROOT / 'artifacts/neon-zero-only.sparse', original, routing)
    after = sparse_save(ROOT / 'artifacts/neon-reduced.sparse', t, routing)
    # Re-expand sparse parameters for the author's unmodified loader. Sparse file
    # is the portable representation; runtime still retains its fixed array slots.
    decoded = sparse_load(ROOT / 'artifacts/neon-reduced.sparse')
    np.savez_compressed(ROOT / 'reduced/neon/weights.npz', **decoded)
    return dict(proof=proof, zero_only=before, reduced=after,
                original_nonzero=sum(int(np.count_nonzero(v)) for k, v in original.items() if k not in routing),
                reduced_nonzero=sum(int(np.count_nonzero(v)) for k, v in t.items() if k not in routing),
                original_numbers=sum(int(v.size) for v in original.values()),
                original_weight_numbers=sum(int(v.size) for k, v in original.items() if k not in routing),
                original_file_bytes=(ROOT / 'baseline/neon/weights.npz').stat().st_size,
                reduced_npz_bytes=(ROOT / 'reduced/neon/weights.npz').stat().st_size)


def fable() -> dict:
    t, counts = dump_load('fable')
    weights, bias = t['W1'], t['nBias']
    outputs = np.stack([t['outMg'], t['outEg'], *t['outK']])
    used = np.any(weights != 0, axis=1)
    live = np.any(outputs != 0, axis=0)
    upper = legal_upper(weights, bias)
    assert np.all(np.abs(weights.astype(np.int64)).sum(axis=1) + np.abs(bias.astype(np.int64)) < 32768)
    seen, pairs, representatives = {}, [], []
    mapping = np.full(len(bias), -1, dtype=np.int32)
    summed = []
    for j in np.flatnonzero(live & (upper > 0)):
        key = (int(bias[j]), weights[j].tobytes())
        if key in seen:
            i = seen[key]
            summed[i] += outputs[:, j].astype(np.int64)
            pairs.append([representatives[i], int(j)])
        else:
            i = len(representatives)
            seen[key] = i
            mapping[j] = i
            representatives.append(int(j))
            summed.append(outputs[:, j].astype(np.int64))
    sums = np.array(summed).T
    assert np.max(np.abs(sums[:2])) <= 4000
    assert np.max(np.abs(sums)) * 8 <= 32767  # ARM's int16 lane product
    assert np.max(np.abs(sums).sum(axis=1)) * 8 < 2**31
    # The mapping is in the already order_blocks() numbering of the dump.
    body = '\n'.join([
        'static void shrink_units(){',
        'static const int map[]={' + ','.join(map(str, mapping)) + '};',
        f'constexpr int count={len(representatives)};',
        'static int16_t tb[NMAX]{},tm[NMAX]{},te[NMAX]{},tk0[NMAX]{},tk1[NMAX]{};',
        'for(int n=0;n<NH;n++)if(map[n]>=0)tb[map[n]]=nBias[n];',
        *[f'tm[{i}]={sums[0,i]};te[{i}]={sums[1,i]};tk0[{i}]={sums[2,i]};tk1[{i}]={sums[3,i]};'
          for i in range(len(representatives))],
        'memcpy(nBias,tb,sizeof tb);memcpy(outMg,tm,sizeof tm);memcpy(outEg,te,sizeof te);memcpy(outK[0],tk0,sizeof tk0);memcpy(outK[1],tk1,sizeof tk1);',
        'auto fix=[&](std::vector<Ent>&v){std::vector<Ent> next;for(auto e:v)if(map[e.idx]>=0){e.idx=map[e.idx];next.push_back(e);}v.swap(next);};',
        'for(int p=0;p<12;p++)for(int s=0;s<64;s++)fix(tmpSpec[p][s]);for(int s=0;s<64;s++)fix(tmpOcc[s]);',
        'NB=(count+7)/8;NH=NB*8;unitCount=count;order_blocks();',
        '}\n'])
    source = (ROOT / 'baseline/fable/engine.cpp').read_text()
    assert source.count('static void init_net() {') == 1
    assert source.count('    order_blocks();\n') == 1
    source = source.replace('    order_blocks();\n', '    order_blocks();\n    shrink_units();\n')
    source = source.replace('static void init_net() {', body + '\nstatic void init_net() {')
    (ROOT / 'reduced/fable/engine.cpp').write_text(source)
    original = canonical_fable(t)
    index_names = {'spec_address', 'occ_address'}
    before = sparse_save(ROOT / 'artifacts/fable-zero-only.sparse', original, index_names, {'spec_value', 'occ_value'})
    proof = dict(original_counts=counts, empty_slots=int(np.sum(~used)),
                 no_outgoing_authored=np.flatnonzero(used & ~live).tolist(),
                 bound_dead_authored=np.flatnonzero(used & (upper <= 0)).tolist(),
                 duplicate_pairs=pairs, representatives=representatives,
                 remaining_units=len(representatives), max_lane_product=int(np.max(np.abs(sums))*8),
                 max_absolute_output_sum=int(np.max(np.abs(sums).sum(axis=1))*8))
    return dict(proof=proof, zero_only=before)


def astra() -> dict:
    t, counts = dump_load('astra')
    # No dense projection is dead: all 16 read positive inputs and feed a nonzero
    # second-layer route. Preserve all floating-point arithmetic and initPure().
    assert all(np.any(t['w1'][i] > 0) for i in range(16))
    assert len({r.tobytes() + t['b1'][i].tobytes() for i, r in enumerate(t['w1'])}) == 16
    pack = sparse_save(ROOT / 'artifacts/astra-reduced.sparse', t)
    restored = sparse_load(ROOT / 'artifacts/astra-reduced.sparse')
    declarations, copies = ['#include <cstdint>', '#include <cstring>'], []
    for key, a in restored.items():
        dims = ''.join(f'[{n}]' for n in a.shape)
        declarations.append(f'static float {key}{dims};')
        bits = a.ravel().view(np.uint32)
        declarations.append(f'static const uint32_t bits_{key}[]={{' + ','.join(hex(int(v)) for v in bits) + '};')
        copies.append(f'std::memcpy({key},bits_{key},sizeof({key}));')
    (ROOT/'reduced/astra/pure_network.h').write_text('\n'.join(declarations) + '\nstatic void initPure(){' + ''.join(copies) + '}\n')
    np.savez(ROOT / 'artifacts/astra-materialized-before.npz', **t)
    np.savez_compressed(ROOT / 'artifacts/astra-materialized-before-compressed.npz', **t)
    return dict(proof=dict(dead=0, duplicates=0, hidden_units=24, note='Engine already specializes its 16 nonzero second-layer connections.'),
                reduced=pack, zero_only=pack, original_numbers=counts['parameters'],
                original_nonzero=sum(int(np.count_nonzero(v)) for v in t.values()),
                original_raw_bytes=sum(v.nbytes for v in t.values()))


def main() -> None:
    (ROOT / 'artifacts').mkdir(exist_ok=True)
    for name in ('neon', 'fable', 'astra'):
        shutil.copytree(ROOT / 'baseline' / name, ROOT / 'reduced' / name, dirs_exist_ok=True)
    report = dict(neon=neon(), fable=fable(), astra=astra())
    write_json(ROOT / 'structure.json', report)
    for name in ('neon', 'astra', 'fable'):
        directory = ROOT / 'reduced' / name
        subprocess.run(['c++', '-O3', '-march=native', '-std=c++17', '-pthread', 'engine.cpp', '-o', 'engine'], cwd=directory, check=True)
        if name != 'fable':
            continue
        out = ROOT / 'dumps' / (name + '-reduced')
        out.mkdir(exist_ok=True)
        subprocess.run(['c++', '-O3', '-std=c++17', '-pthread', '-I'+str(directory), '-I'+str(ROOT/'regen'), str(ROOT/'regen/fable_dump.cpp'), '-o', str(ROOT/'build-files/fable-reduced-dump')], check=True)
        subprocess.run([str(ROOT/'build-files/fable-reduced-dump'), str(out)], check=True)
        tensors, counts = dump_load('fable-reduced')
        report['fable']['reduced'] = sparse_save(ROOT/'artifacts/fable-reduced.sparse', canonical_fable(tensors), {'spec_address', 'occ_address'}, {'spec_value', 'occ_value'})
        report['fable']['reduced_counts'] = counts
    write_json(ROOT / 'structure.json', report)
    print({name: v['reduced'] for name, v in report.items()}, flush=True)


if __name__ == '__main__':
    main()
