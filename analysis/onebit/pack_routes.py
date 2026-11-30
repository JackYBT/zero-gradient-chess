from common import ROOT,write_json,sha
import json,struct,zlib
out=ROOT/'artifacts';out.mkdir(exist_ok=True);report={}
for net in ('neon','fable'):
 original=(ROOT.parent/'shrink/artifacts'/f'{net}-materialized.raw').read_bytes();r=json.loads((ROOT/f'{net}-fixed-routes.json').read_text());rows=[];start=0
 for v in r['route_values']:
  n=abs(v);count=0
  while n:
   d=0 if n%2==0 else 2-n%4;count+=d!=0;n=(n-d)//2
  rows.append(struct.pack('<qII',v,start,start+count));start+=count
 assert start==r['edge_count']
 data=b'ONEBIT01'+struct.pack('<QII',len(original),len(rows),start)+original+b''.join(rows)+b''.join(struct.pack('<bB',s,e) for s,e in r['edges'])
 p=out/f'{net}-binary-routing.bin';p.write_bytes(data);q=p.with_suffix('.zlib');q.write_bytes(zlib.compress(data,9));assert zlib.decompress(q.read_bytes())==data
 length,nr,ne=struct.unpack_from('<QII',data,8);assert data[24:24+length]==original
 report[net]=dict(bytes=len(data),bits=8*len(data),compressed_bytes=q.stat().st_size,sha256=sha(p),roundtrip='PASS',native_engine_bytes={v:(ROOT/v/net/'engine').stat().st_size for v in ('baseline','reduced')},note='Exact portable container of retained typed route-label/float/bias arrays plus fixed signed-shift dictionary. Includes original dense-container schema metadata. Engine uses the equivalent generated C++ header, not this container as a native loader.')
write_json(ROOT/'routing-storage.json',report);print(report)
