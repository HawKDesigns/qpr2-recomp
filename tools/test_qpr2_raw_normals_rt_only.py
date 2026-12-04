"""Smooth per-vertex normals are built only when traced shadows are on.

They feed nothing but nv2a_gpu_rt.hlsl (meta[16]; size 0 reads as "no
normals", the depth-derivative fallback). With RECOMP_RT_SHADOWS off they
were built for every mesh made resident, about 300 a frame in the December 1
Dunes countdown, ~5% of the executor. RT-on behaviour is unchanged
(test_qpr2_rt_frame.py checks the generated normals with RT on).
"""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
geo = (root / 'third_party/xboxrecomp/src/kernel/nv2a_gpu_geometry_impl.inc').read_text()
hlsl = (root / 'third_party/xboxrecomp/src/kernel/nv2a_gpu_rt.hlsl').read_text()
want = geo[geo.index('static int gpu_raw_want_normals(void)'):geo.index('static int gpu_raw_resident(NvRawMesh *m)')]
assert 'getenv("RECOMP_RT_SHADOWS")' in want and 'atoi(e)>0' in want, 'keyed off the RT setting'
resident = geo[geo.index('static int gpu_raw_resident(NvRawMesh *m)'):]
resident = resident[:resident.index('\n}\n')]
assert 'unsigned normals=m->points && m->vertices && gpu_raw_want_normals()?m->vertices*4u:0u;' in resident
assert resident.index('if(normals){meta[16].stride=') < resident.index('gpu_raw_normals(m,packed);')
assert resident.count('gpu_raw_normals(') == 1 and 'if(normals){' in resident, 'built only when wanted'
assert 'if(index_entry.size==0u)return -1.0f;' in hlsl, 'the RT shader reads size 0 as no normals'
print('PASS: RT normals built only with RECOMP_RT_SHADOWS on; size 0 is the shader\'s "none"')
