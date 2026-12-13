"""Build Scion's direct Mali Metal backend with the local iOS ARM64 toolchain."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess


def build():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mesa-build', type=Path)
    parser.add_argument('--star2lte', action='store_true')
    parser.add_argument('--depth-stencil', action='store_true')
    parser.add_argument('--legacy-abi', action='store_true')
    parser.add_argument('--pass-profile', action='store_true', help='build a separate sampled pass profiler for the star2lte transport')
    parser.add_argument('--early-zs', action='store_true', help='test Mesa-style early depth/stencil handling')
    parser.add_argument('--clip-tiles', action='store_true', help='test fragment job bounds based on draw scissors')
    parser.add_argument('--cache-stats', action='store_true', help='build persistent shader-cache telemetry')
    parser.add_argument('--inflight-limit', type=int, choices=range(1, 9), default=8)
    args = parser.parse_args()
    if args.depth_stencil and not args.star2lte:
        parser.error('--depth-stencil requires --star2lte')
    if args.legacy_abi and not args.depth_stencil:
        parser.error('--legacy-abi requires --depth-stencil')
    if args.pass_profile and not args.legacy_abi:
        parser.error('--pass-profile requires --legacy-abi')
    if args.early_zs and not args.legacy_abi:
        parser.error('--early-zs requires --legacy-abi')
    if args.clip_tiles and not args.legacy_abi:
        parser.error('--clip-tiles requires --legacy-abi')
    workspace = Path('/path/to/development-workspace')
    project = Path('/path/to/scion-build')
    pinned = '2b350039e3c0f7a5239b6f950cb33f4576a167e0'
    source = project / 'build/mali-metal-upstream-2b35003'
    variant = 'star2lte' if args.star2lte else 'starbite'
    if args.depth_stencil:
        variant += '-depth-stencil'
    if args.legacy_abi:
        variant += '-legacy'
    if args.pass_profile:
        variant += '-profile'
    if args.early_zs:
        variant += '-early-zs'
    if args.clip_tiles:
        variant += '-clip-tiles'
    if args.cache_stats:
        variant += '-cache-stats'
    build_dir = project / f'build/mali-metal-ios165-2b35003-{variant}'
    report_dir = workspace / 'artifacts/star2lte-direct-mali-2b35003'
    mesa = args.mesa_build or source / 'mesa-ios165'
    report_dir.mkdir(exist_ok=True)
    build_dir.mkdir(exist_ok=True)
    gen = build_dir / 'gen'
    gen.mkdir(exist_ok=True)
    backend = source / 'mali-metal'
    if args.depth_stencil:
        backend = build_dir / 'mali-metal'
        checkout = workspace / 'sources/scion-metal-upstream/mali-metal'
        for directory in ('include', 'src', 'tables', 'tools'):
            shutil.copytree(checkout / directory, backend / directory, dirs_exist_ok=True)
    bridge = source / 'tools/ios27/metal2/bridge'
    air = source / 'tools/mesa/air'
    drm = source / 'tools/ios27/mesa-ios/starbite-drm'
    if args.star2lte:
        drm = project / 'xnu-deps/build/panvk-native/native-src/src/hakios-drm'
    sdk = Path('/path/to/theos/sdks/iPhoneOS16.5.sdk')
    target = ['-target', 'arm64-apple-ios16.5', '-isysroot', str(sdk)]
    clang = ['/usr/bin/clang', *target]

    entry = next(item for item in json.loads((mesa / 'compile_commands.json').read_text())
                 if item['file'].endswith('/pan_desc.c') and 'libpan-arch-v6' in item['command'])
    mesa_flags = []
    for flag in shlex.split(entry['command']):
        if flag.startswith('-I'):
            mesa_flags.append('-I' + os.path.normpath(Path(entry['directory']) / flag[2:]))
        elif flag.startswith(('-D', '-U')) and not flag.startswith(('-DPAN_ARCH', '-DPACKAGE')) and '"' not in flag:
            mesa_flags.append(flag)
    mesa_flags.append('-I' + str(mesa / 'src/panfrost/lib'))
    subprocess.run(['python3', backend / 'tools/gen-stubs.py', bridge / 'NativeMetalObjects.h',
                    backend / 'src/objects.c', gen], check=True)
    includes = ['-I' + str(p) for p in (drm, bridge, gen, air, backend / 'include', backend / 'src',
                                       backend / 'tables/include')]
    sources = [backend / 'src' / (name + '.c') for name in
               ('encoder', 'frame', 'shaders', 'air', 'objects', 'fake_gpu', 'drm_gpu')]
    sources += sorted((backend / 'tables/src').glob('*.c'))
    sources += [air / (name + '.c') for name in (
        'air_bitcode', 'air_fc', 'air_layout', 'air_metallib', 'air_module', 'air_print', 'air_stitch',
        'air_lower_nir', 'air_to_nir', 'air_intrinsics')]
    sources.append(gen / 'stubs.c')
    if args.star2lte:
        transport = build_dir / 'drm_gpu.c'
        text = (backend / 'src/drm_gpu.c').read_text()
        changes = {
            '#include "xf86drm.h"': '#include "xf86drm.h"\n#include "hakios-native-posix.h"\n'
                'int star2lte_drm_import_host(int fd, void *address, uint64_t size, uint32_t *handle);\n'
                'int star2lte_drm_sync_surface(uint32_t handle, uint64_t offset, uint64_t length);',
            '   static int named;\n   uint64_t skipped = 0;':
                '   if (star2lte_drm_sync_surface(bo->handle, offset, size) == 0)\n'
                '      return size;\n'
                '   static int named;\n   uint64_t skipped = 0;',
            '#define MM_DRM_IMPORT_PAGE_MASK 16383u': '#define MM_DRM_IMPORT_PAGE_MASK ((uintptr_t)getpagesize() - 1u)',
            '#if !MM_DRM_MMAP_IS_ADDRESS\n   if (bo->mapped && bo->cpu)':
                '#if defined(__APPLE__)\n   if (bo->mapped && bo->cpu)\n'
                '      hakios_native_drm_unmap_checked(bo->handle, bo->cpu);\n'
                '#elif !MM_DRM_MMAP_IS_ADDRESS\n   if (bo->mapped && bo->cpu)',
            '#if MM_DRM_MMAP_IS_ADDRESS\n   bo.cpu = (void *)(uintptr_t)m.offset;':
                '#if defined(__APPLE__)\n   size_t mapped_bytes;\n'
                '   bo.cpu = hakios_native_drm_map_checked(bo.handle, size, &mapped_bytes);\n'
                '   if (bo.cpu == MAP_FAILED) {\n'
                '      mm_set_error("mali-metal: HakiosMali BO map: %s", strerror(errno));\n'
                '      drm_close(g, &bo);\n      return false;\n   }\n   bo.mapped = true;\n'
                '#elif MM_DRM_MMAP_IS_ADDRESS\n   bo.cpu = (void *)(uintptr_t)m.offset;',
            'if (starbite_drm_import_host(': 'if (star2lte_drm_import_host(',
            'no Panfrost device (starbite-drm)': 'no Panfrost device (HakiosMali)',
        }
        for original, replacement in changes.items():
            if text.count(original) != 1:
                raise SystemExit(f'Unexpected Scion transport source at {original}')
            text = text.replace(original, replacement)
        transport.write_text(text)
        sources[sources.index(backend / 'src/drm_gpu.c')] = transport
        shim = build_dir / 'hakios.drm.c'
        shim_text = (drm / 'hakios.drm.c').read_text()
        if args.pass_profile:
            marker = '    request->jc = chain;'
            assert shim_text.count(marker) == 1
            shim_text = '''
#include <stdint.h>
static _Thread_local uint64_t last_kernel_ticket;
uint64_t star2lte_drm_last_kernel_ticket(void) { return last_kernel_ticket; }
''' + shim_text.replace(marker, '    last_kernel_ticket = error ? 0 : sequence;\n' + marker)
        shim.write_text(shim_text + '''

/* Use the connection that owns the imported surface's buffer handle. */
int star2lte_drm_sync_surface(uint32_t handle, uint64_t offset, uint64_t length)
{
    struct hakios_mali_host_sync request = {
        HAKIOS_MALI_HOST_SYNC_VERSION, handle, offset, length
    };
    return call(HAKIOS_MALI_HOST_SYNC_SELECTOR, &request, sizeof(request));
}
''')
        sources.append(shim)
        sources.extend(drm / name for name in ('hakios-native-surface-fd.c', 'hakios-native-posix.c',
                                              'hakios-native-sync.c'))
        sources.append(workspace / 'tools/phone/direct-mali-star2lte.c')
    else:
        sources.extend((drm / 'starbite_drm.c', drm / 'starbite_diag.c'))
    if args.legacy_abi:
        subprocess.run(['python3', workspace / 'tools/wsl/gen-direct-mali-legacy-abi.py',
                        backend / 'tools/gen-stubs.py',
                        workspace / 'sources/HakiOS-Scion/tools/metal/bridge/NativeMetalObjects.h',
                        bridge / 'NativeMetalObjects.h', gen], check=True)
        sources.extend((workspace / 'tools/phone/direct-mali-legacy.c', gen / 'legacy-forwarders.s'))

    def compile_source(path):
        obj = build_dir / (path.stem + '.o')
        if path.suffix == '.s':
            result = subprocess.run([*clang, '-c', path, '-o', obj], capture_output=True, text=True)
            return path, obj, result
        command = [*clang, '-std=c11', '-O2', '-DPAN_ARCH=6', '-D_DARWIN_C_SOURCE',
                   f'-DMO_DEFAULT_INFLIGHT_CBS={args.inflight_limit}',
                   *(['-DSCION_PASS_PROFILE'] if args.pass_profile else []),
                   *(['-DSCION_EARLY_ZS'] if args.early_zs else []),
                   *(['-DSCION_CLIP_TILES'] if args.clip_tiles else []),
                   *(['-DSCION_CACHE_STATS'] if args.cache_stats else []),
                   '-Wall', '-Wno-unused-function',
                   *includes, *mesa_flags, '-c', str(path), '-o', str(obj)]
        result = subprocess.run(command, capture_output=True, text=True)
        return path, obj, result

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(compile_source, sources))
    log = report_dir / f'ios-build-{variant}.log'
    log.write_text('\n'.join(f'{path.name}: {result.returncode}\n{result.stdout}{result.stderr}'
                             for path, _, result in results))
    failures = [(p, result) for p, _, result in results if result.returncode]
    if failures:
        for path, result in failures:
            print(path.name, '\n'.join(result.stderr.splitlines()[:9]), flush=True)
        raise SystemExit(1)

    # ld64 resolves archive members across the list. Keep the driver ABI as the only public symbols.
    archives = ['libpan-arch-v6.a', 'libpan-format-v6.a', 'libpanfrost_lib.a', 'libpanfrost_bifrost.a',
                'libpanfrost_midgard.a', 'libpanfrost_compiler.a', 'libpanfrost_bifrost_disasm.a',
                'libpanfrost_valhall_disasm.a', 'libpanfrost_midgard_disasm.a', 'libpanfrost_decode.a',
                'libpanfrost_model_lib.a', 'libpanfrost_shared.a', 'libnir.a', 'libcompiler.a',
                'libmesa_util.a', 'libblake3.a', 'libmesa_util_c11.a']
    selected = {p.name: p for p in (mesa / 'src').rglob('*.a') if p.name in archives
                or p.name.startswith('libpandecode-arch-')}
    if 'libpan-arch-v6.a' not in selected or 'libnir.a' not in selected:
        raise SystemExit('Missing Mesa Bifrost or NIR archives')
    binary = report_dir / f'libmali_metal_{variant}.dylib'
    exports = build_dir / 'exported-symbols.txt'
    exports.write_text('_mmd_abi\n_mmd_abi_count\n_mm_set_refusal_hook\n_mm_set_log_hook\n'
                       + ('_star2lte_mmd_buffer_new_iosurface\n' if args.star2lte else ''))
    if args.legacy_abi:
        exports.write_text(exports.read_text() + (gen / 'legacy-symbols.txt').read_text())
    install_name = ('/redwood/lib/libmali_metal_legacy.dylib' if args.legacy_abi
                    else '@loader_path/libmali_metal.dylib')
    command = [*clang, '--ld-path=' + str(project / 'xnu-deps/host/bin/ld64'), '-dynamiclib',
               '-Wl,-install_name,' + install_name, '-Wl,-dead_strip',
               '-Wl,-exported_symbols_list,' + str(exports), '-o', str(binary),
               *(str(obj) for _, obj, _ in results), *(str(p) for p in selected.values()),
               '-framework', 'IOKit', '-framework', 'CoreFoundation', '-framework', 'IOSurface', '-lc++', '-lz']
    with log.open('a') as stream:
        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        print('\n'.join(log.read_text().splitlines()[-30:]))
        raise SystemExit(result.returncode)
    symbols = subprocess.check_output(['llvm-nm', '--defined-only', '--extern-only', binary], text=True)
    assert {line.split()[-1] for line in symbols.splitlines() if line.strip()} >= set(exports.read_text().split())
    if args.star2lte:
        probe = report_dir / ('direct-mali-probe' + variant.removeprefix('star2lte'))
        subprocess.run([*clang, '--ld-path=' + str(project / 'xnu-deps/host/bin/ld64'),
                        '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', *includes,
                        '-DSCION_DEPTH_STENCIL=' + str(int(args.depth_stencil)),
                        str(workspace / 'tools/phone/direct-mali-probe.c'),
                        *(str(obj) for _, obj, _ in results), *(str(p) for p in selected.values()),
                        '-framework', 'IOKit', '-framework', 'CoreFoundation', '-framework', 'IOSurface',
                        '-lc++', '-lz', '-Wl,-dead_strip', '-o', str(probe)], check=True)
    manifest = {'source_commit': pinned, 'target': 'arm64-apple-ios16.5', 'file': binary.name,
                'sha256': hashlib.sha256(binary.read_bytes()).hexdigest(),
                'transport': 'HakiosMali' if args.star2lte else 'StarbiteMali',
                'star2lte_transport_adapted': args.star2lte,
                'depth_stencil_changes': args.depth_stencil,
                'legacy_frontend_abi': args.legacy_abi,
                'hardware_tested': False, 'inflight_limit': args.inflight_limit}
    if args.depth_stencil:
        manifest['backend_upstream_commit'] = 'f4dc4f882d4707fc0456aeaacde643db6796f17a'
        manifest['overlay'] = {name: hashlib.sha256((backend / name).read_bytes()).hexdigest() for name in
                               ('include/mali_metal.h', 'src/mm_private.h', 'src/encoder.c', 'src/frame.c',
                                'src/objects.c', 'src/shaders.c', 'src/air.c', 'src/drm_gpu.c', 'src/fake_gpu.c',
                                'src/ycbcr.h')}
    if args.star2lte:
        manifest['probe_sha256'] = hashlib.sha256(probe.read_bytes()).hexdigest()
    if args.pass_profile:
        manifest['sampled_pass_profile'] = True
    if args.early_zs:
        manifest['early_zs'] = True
    if args.clip_tiles:
        manifest['clip_tiles'] = True
    (report_dir / f'ios-build-{variant}.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    build()
