"""Finalize storage measurements without changing any verified engine."""
from __future__ import annotations

import json
import struct
import zlib

from common import ROOT, dense_load, dump_load, np, sha, write_json
from build_shrink import canonical_fable


def main() -> None:
    data=json.loads((ROOT/'structure.json').read_text())
    for name in ('neon','fable','astra'):
        if name=='neon':
            tensors=dict(np.load(ROOT/'baseline/neon/weights.npz'))
            routing={k for k in tensors if k.startswith('l2_')}
        elif name=='fable':
            raw,counts=dump_load(name)
            tensors=canonical_fable(raw)
            routing={'spec_address','occ_address'}
            spec,occ=raw['spec_entries'],raw['occ_entries'];used=np.any(raw['W1']!=0,axis=1)
            values=np.concatenate([spec[:,3],np.repeat(occ[:,2],12),raw['nBias'][used],raw['outMg'][used],raw['outEg'][used],raw['outK'][:,used].ravel(),raw['psqMg'].ravel(),raw['psqEg'].ravel(),np.tile(raw['phaseW'],2),raw['tempo'],raw['l2Bias'],raw['l2Cap'],raw['l2Out']])
            assert len(values)==176305
            data[name]['original_weight_numbers']=int(values.size)
            data[name]['original_nonzero']=int(np.count_nonzero(values))
            data[name]['reduced_nonzero']=data[name]['reduced']['coefficient_values']
        else:
            tensors,counts=dump_load(name);routing=set()
            data[name]['reduced_nonzero']=data[name]['original_nonzero']
        header=json.dumps([dict(name=k,dtype=a.dtype.str,shape=a.shape) for k,a in tensors.items()],separators=(',',':')).encode()
        raw_bytes=b'DENSE001'+struct.pack('<I',len(header))+header+b''.join(a.tobytes() for a in tensors.values())
        raw_path=ROOT/'artifacts'/f'{name}-materialized.raw'
        compressed_path=ROOT/'artifacts'/f'{name}-materialized.zlib'
        raw_path.write_bytes(raw_bytes);compressed_path.write_bytes(zlib.compress(raw_bytes,9))
        assert zlib.decompress(compressed_path.read_bytes())==raw_bytes
        restored=dense_load(compressed_path)
        assert all(restored[k].dtype==a.dtype and restored[k].shape==a.shape and restored[k].tobytes()==a.tobytes() for k,a in tensors.items())
        data[name]['materialized_before']=dict(bytes=len(raw_bytes),raw_tensor_bytes=sum(a.nbytes for a in tensors.values()),
                zlib_bytes=compressed_path.stat().st_size,
                roundtrip='PASS',
                coefficient_slots=sum(a.size for k,a in tensors.items() if k not in routing),
                routing_slots=sum(a.size for k,a in tensors.items() if k in routing),
                stored_numbers=sum(a.size for a in tensors.values()))
        data[name]['engine_bytes']={variant:(ROOT/variant/name/'engine').stat().st_size for variant in ('baseline','reduced')}
        data[name]['engine_hashes']={variant:sha(ROOT/variant/name/'engine') for variant in ('baseline','reduced')}
    data['neon']['units']=dict(declared_activation_sites=11158,unique_live_sites=9807,
        definition='Linear skip 24; rays 518; pawn-map 1024; pawn structure 512; king bucket sites 32x48; safe 2x64; derived 22x64; pooled 92x64; mobility 8x3; H4 96 paired gates. Excludes bilinear L2 routing edges and final outputs.',
        removed=dict(bound_psq=420,bound_king=436,ray_duplicates=108,pstruct_duplicates=20,psq_duplicates=220,king_duplicates=63,h4_no_output=20,zero_derived_sites=64),
        allocated_slots='Fixed array dimensions retained; these are graph sites, not physical buffer sizes.')
    data['fable']['units']=dict(authored_first_hidden_before=6968,unique_live_first_hidden_after=6936,active_padded_slots_before=10128,active_padded_slots_after=6936,fixed_buffer_capacity_before=16384,fixed_buffer_capacity_after=16384,second_hidden_before=8,second_hidden_after=8)
    data['astra']['units']=dict(first_hidden_before=16,first_hidden_after=16,second_hidden_before=8,second_hidden_after=8)
    write_json(ROOT/'structure.json',data)
    originals=json.loads((ROOT/'source-hashes.json').read_text())
    assert all(sha(ROOT/p)==h for p,h in originals.items())
    # Verify copied source files still match the read-only release, excluding
    # generated binaries (not part of source-hashes.json).
    release=ROOT.parents[1]
    compared=0
    for relative in originals:
        copied=ROOT/relative
        name=copied.parent.name
        src=next((release/'authors'/name).iterdir())/copied.name
        assert src.read_bytes()==copied.read_bytes()
        compared+=1
    write_json(ROOT/'source-integrity.json',dict(status='PASS',files=compared,baseline_source_unchanged=True,release_matches_original_copies=True))
    print({k:dict(nonzero=v['reduced_nonzero'],file_bytes=v['reduced']['bytes']) for k,v in data.items()})


if __name__=='__main__':main()
