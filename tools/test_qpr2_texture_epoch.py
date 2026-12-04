"""Texture cache epochs: a byte comparison per texture per FIFO slice, not per draw.

Through the production gpu_texture: equal executor and publication epochs reuse
a slot without comparing bytes; a new executor epoch (next FIFO slice, fence,
CPU write), a readback publication, a zero epoch (sources that never set one)
or RECOMP_GPU_TEXTURE_EPOCH=0 compare again, so changed bytes are decoded anew.
"""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = root / 'tools/test_qpr2_gpu_device.py'
scope = {'__file__': str(source)}
exec(compile(source.read_text().split('with tempfile.TemporaryDirectory(')[0], str(source), 'exec'), scope)
api = scope['api']
fixture = scope['fixture'].split('int main(')[0]
kernel = root / 'third_party/xboxrecomp/src/kernel'
main = r'''
/* A fake guest write watch: pages "protected" by the renderer stay clean
 * until the test writes through fake_write. */
static int fake_protects,fake_dirty;static uint64_t fake_stamp=7;
static int fake_protect(const void *a,size_t n,uint64_t *stamp){(void)a;(void)n;++fake_protects;fake_dirty=0;*stamp=++fake_stamp;return 1;}
static int fake_clean(const void *a,size_t n,uint64_t stamp,size_t *head,size_t *tail){(void)a;(void)n;(void)stamp;*head=*tail=0;return !fake_dirty;}
static const NvGpuWriteWatch fake_watch={fake_protect,fake_clean,NULL};
static int watch_mode(void){
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);setenv("RECOMP_GPU_TEXTURE_EPOCH","1",1);
 native_supported=1;coverage_tier=3;
 assert(nv_gpu_available());nv_gpu_set_write_watch(&fake_watch);
 static uint32_t pixels[256];NvGpuTextureSource src={0};
 NvGpuTexture meta={0};meta.valid=1;meta.width=meta.height=16;meta.format=0x12;
 for(unsigned p=0;p<256;p++)pixels[p]=0xFF000000u+p;
 src.raw=(const uint8_t*)pixels;src.bytes=sizeof pixels;src.opaque=pixels;src.decode=decode;src.write_epoch=1;
 ++g.tick;GpuTexture *slot=gpu_texture(&meta,&src);assert(slot && g.texture_updates==1 && !fake_protects);
 /* Next slice: compared once, then watched. */
 src.write_epoch=2;++g.tick;assert(gpu_texture(&meta,&src)==slot && fake_protects==1 && slot->watch_stamp);
 /* Later slices: the clean watch replaces the comparison. */
 for(unsigned e=3;e<10;e++){src.write_epoch=e;++g.tick;assert(gpu_texture(&meta,&src)==slot);}
 assert(g.texture_watch_hits==7 && fake_protects==1);
 /* A write breaks the watch: compared again and decoded anew. */
 pixels[9]=0xFF999999u;fake_dirty=1;src.write_epoch=10;++g.tick;slot=gpu_texture(&meta,&src);
 assert(slot && slot->decoded[9]==0xFF999999u && g.texture_updates==2 && g.texture_watch_breaks==1);
 printf("PASS: write watch replaces cross-slice comparisons (%llu watched hits); a write falls back to comparison and decodes the change\n",
   (unsigned long long)g.texture_watch_hits);
 return 0;
}
int main(int argc,char **argv){
 if(argc>1 && !strcmp(argv[1],"watch"))return watch_mode();
 int enabled=argc==1;
 setenv("RECOMP_GPU_RASTER","1",1);setenv("RECOMP_GPU_ASYNC","0",1);
 setenv("RECOMP_GPU_TEXTURE_EPOCH",enabled?"1":"0",1);
 native_supported=1;coverage_tier=3;
 assert(nv_gpu_available() && g.native && g.texture_epoch==enabled);
 static uint32_t pixels[256];NvGpuTextureSource src={0};
 NvGpuTexture meta={0};meta.valid=1;meta.width=meta.height=16;meta.format=0x12;
 for(unsigned p=0;p<256;p++)pixels[p]=0xFF000000u+p;
 src.raw=(const uint8_t*)pixels;src.bytes=sizeof pixels;src.opaque=pixels;src.decode=decode;
 src.write_epoch=7;
 ++g.tick;GpuTexture *slot=gpu_texture(&meta,&src);
 assert(slot && slot->decoded[5]==pixels[5] && g.texture_updates==1);
 /* Same slice: proven by epochs. */
 for(unsigned i=0;i<10;i++){++g.tick;assert(gpu_texture(&meta,&src)==slot);}
 assert(g.texture_hits==10 && g.texture_epoch_hits==(enabled?10u:0u));
 /* Next slice, bytes unchanged: compared once, then proven again. */
 src.write_epoch=8;++g.tick;assert(gpu_texture(&meta,&src)==slot);
 assert(g.texture_epoch_hits==(enabled?10u:0u) && g.texture_updates==1);
 ++g.tick;assert(gpu_texture(&meta,&src)==slot);
 assert(g.texture_epoch_hits==(enabled?11u:0u));
 /* Next slice with new bytes: decoded anew. */
 pixels[5]=0xFF123456u;src.write_epoch=9;++g.tick;slot=gpu_texture(&meta,&src);
 assert(slot && slot->decoded[5]==0xFF123456u && g.texture_updates==2);
 /* A readback publication within the slice (render to this texture's
  * memory): compared again, decoded anew. */
 pixels[6]=0xFF654321u;++g.publish_epoch;++g.tick;slot=gpu_texture(&meta,&src);
 assert(slot && slot->decoded[6]==0xFF654321u && g.texture_updates==3);
 /* A source without an epoch is always compared. */
 src.write_epoch=0;pixels[7]=0xFF0F0F0Fu;++g.tick;slot=gpu_texture(&meta,&src);
 assert(slot && slot->decoded[7]==0xFF0F0F0Fu && g.texture_updates==4);
 uint64_t before=g.texture_epoch_hits;++g.tick;assert(gpu_texture(&meta,&src)==slot);
 assert(g.texture_epoch_hits==before);
 printf("PASS: epoch=%d texture hits=%llu proven by epoch=%llu updates=%llu\n",enabled,
   (unsigned long long)g.texture_hits,(unsigned long long)g.texture_epoch_hits,
   (unsigned long long)g.texture_updates);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='qpr2-texture-epoch-') as folder:
    p = Path(folder)
    for name in ['windows.h', 'd3d11.h', 'd3d11_3.h', 'd3dcompiler.h', 'dxgi.h']:
        (p / name).write_text('/* mock API */\n')
    test = p / 'fixture.c'
    test.write_text(api + 'ptrdiff_t xbox_GetMemoryOffset(void){return 0;}\n#include "' +
                    str(kernel / 'nv2a_gpu_raster.c') + '"\n' + fixture + main)
    exe = p / 'fixture'
    subprocess.run(['gcc', '-std=gnu11', '-O2', '-Werror=implicit-function-declaration',
                    '-Werror=incompatible-pointer-types', '-I' + str(p), '-I' + str(root / 'tools'),
                    '-I' + str(kernel), '-I' + str(kernel.parent), str(test),
                    str(kernel / 'nv2a_vsh_interp.c'), str(kernel / 'nv2a_gpu_tiles.c'),
                    '-pthread', '-lm', '-o', str(exe)], check=True)
    for name, args in [('off', ['off']), ('on', []), ('watch', ['watch'])]:
        cwd = p / name
        cwd.mkdir()
        subprocess.run([str(exe), *args], cwd=cwd, check=True, timeout=120)
