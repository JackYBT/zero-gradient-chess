from common import ROOT,np,dump_load,write_json
import shutil,subprocess,re,os
# Run with bounded numerical threads; see README.md.
# Canonical signed digit paths: selectors retain their original integer labels.
# Each selected path consists solely of signed powers of two; selector labels
# are routing metadata, not multiplied connection coefficients.
header=r'''#pragma once
#include <cstdint>
static inline int64_t binary_product(int64_t x, int64_t selector) {
    const bool neg=(x<0)!=(selector<0);
    uint64_t a=x<0?uint64_t(-x):uint64_t(x);
    uint64_t n=selector<0?uint64_t(-selector):uint64_t(selector);
    int64_t sum=0; unsigned shift=0;
    while(n){
        int digit=(n&1)?2-int(n&3):0;
        if(digit){int64_t term=int64_t(a<<shift);sum+=digit>0?term:-term;}
        n=digit>0?(n-1)>>1:digit<0?(n+1)>>1:n>>1;++shift;
    }
    return neg?-sum:sum;
}
static inline int64_t binary_value(int64_t selector){return binary_product(1,selector);}
'''
for net in ('neon','fable'):
 shutil.copytree(ROOT/'baseline'/net,ROOT/'reduced'/net,dirs_exist_ok=True)
 (ROOT/'reduced'/net/'binary_edges.h').write_text(header)
s=(ROOT/'baseline/neon/purenet_v21.hpp').read_text();s='#include "binary_edges.h"\n'+s
# Scalar integer affine products only; leave every float expression unchanged.
for old,new in [
 ('static_cast<int32_t>(v) * pstruct_w0[j]','binary_product(v,pstruct_w0[j])'),
 ('static_cast<int32_t>(v) * pstruct_w1[j]','binary_product(v,pstruct_w1[j])'),
 ('static_cast<int32_t>(clamped[ex.j]) * ex.val','binary_product(clamped[ex.j],ex.val)')]:
 assert old in s;s=s.replace(old,new)
s=re.sub(r'\b(vw|vb) \* (W_k_out_(?:mg|eg|un)\[i\])',r'binary_product(\1,\2)',s)
s=re.sub(r'\b(cnt|c) \* (e\.w[01])',r'binary_product(\1,\2)',s)
s=re.sub(r'([+-]=) ((?:snz|tnz)\[k\]\.val);',r'\1 binary_value(\2);',s)
s=s.replace('s += t.second;','s += binary_value(t.second);')
(ROOT/'reduced/neon/purenet_v21.hpp').write_text(s)
s=(ROOT/'baseline/neon/engine.cpp').read_text()
s=re.sub(r'([+-]=) (nz\[k\]\.val|wl\[i\]|NET\.W_lin\[f\]\[i\]|NET\.(?:sq_ray|feat_ray|wk)_nz\[k\]\.val);',r'\1 binary_value(\2);',s)
(ROOT/'reduced/neon/engine.cpp').write_text(s)
s=(ROOT/'baseline/fable/engine.cpp').read_text();s='#include "binary_edges.h"\n'+s
# All vmadd variants use the same bounded int64 signed-digit accumulation.
lines=s.splitlines()
body='static inline v32 vmadd(v16 a,v16 b){v32 r;for(int i=0;i<4;i++)r[i]=int32_t(binary_product(a[2*i],b[2*i])+binary_product(a[2*i+1],b[2*i+1]));return r;}'
lines=[body if line.startswith('static inline v32 vmadd(') else line for line in lines];s='\n'.join(lines)+'\n'
# Input vector updates retain the original int16 narrowing after each coefficient.
pos=s.index('static inline int hsum')
s=s[:pos]+'''static inline v16 binary_col(v16 o,v16 w,int sign){v16 r;for(int i=0;i<8;i++)r[i]=int16_t(int64_t(o[i])+(sign>0?binary_value(w[i]):-binary_value(w[i])));return r;}
'''+s[pos:]
s=s.replace('sign > 0 ? o + w[i] : o - w[i]','binary_col(o,w[i],sign)')
s=s.replace('*zp = *zp + w[i];','*zp = binary_col(*zp,w[i],1);').replace('*zp = *zp - w[i];','*zp = binary_col(*zp,w[i],-1);')
s=s.replace('h * l2Out[j]','binary_product(h,l2Out[j])')
for coef in ('outMg[i]','outEg[i]','outK[0][i]','outK[1][i]'):
 s=s.replace('a * '+coef,'binary_product(a,'+coef+')')
s=re.sub(r'([+-]=) (psqMg\[pc\]\[s\]|psqEg\[pc\]\[s\]|phaseW\[pc % 6\]|w1W\[off \+ i\]\[j\]);',r'\1 binary_value(\2);',s)
(ROOT/'reduced/fable/engine.cpp').write_text(s)
for net in ('neon','fable'):
 subprocess.run(['c++','-O3','-march=native','-std=c++17','-pthread','engine.cpp','-o','engine'],cwd=ROOT/'reduced'/net,check=True)
 print('BUILT',net,flush=True)
