"""Package the hardware probe in the exact retained iOS BOOT with a private ramdisk."""
import argparse
from hashlib import file_digest, sha1, sha256
import json
from pathlib import Path
import plistlib
import shutil
import struct
import subprocess


WORKSPACE = Path('/path/to/development-workspace')
PROJECT = Path('/path/to/scion-build')
BASE = WORKSPACE / 'artifacts/star2lte-ios-game-native-cache-v1'
ARTIFACTS = WORKSPACE / 'artifacts/star2lte-direct-mali-2b35003'
EXPECTED_BOOT = '7d6db4e69a39272b04c1f325a7240b065e8c3c63429e17bcac7d2a2c1eb80dea'
EXPECTED_ROOT = 'c5cc25a778f3da49c858946a719ed727f19e1e38ea1a4597e4244188b8ec0396'


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def repack_boot(old, ramdisk, cmdline=None):
    kernel_size, _, android_ramdisk_size = struct.unpack_from('<III', old, 8)
    page, version = struct.unpack_from('<II', old, 36)
    assert old[:8] == b'ANDROID!' and (page, version) == (2048, 1)
    payload = old.index(b'XNUP', page, page + kernel_size)
    end = payload + 8 + struct.unpack_from('<I', old, payload + 4)[0]
    cursor = payload + 8
    records = []
    while cursor + 24 <= end:
        name, size, reserved = struct.unpack_from('<16sII', old, cursor)
        name = name.rstrip(b'\0')
        cursor += 24
        if not name:
            break
        assert not reserved and cursor + size <= end
        records.append((name, old[cursor:cursor + size]))
        cursor += size + (-size % 16)
    assert len(records) == len(dict(records))
    assert sha256(dict(records)[b'ramdisk']).hexdigest() == EXPECTED_ROOT
    replacements = {b'ramdisk': ramdisk}
    if cmdline is not None:
        assert b'cmdline' in dict(records)
        replacements[b'cmdline'] = cmdline.encode('ascii') + b'\0'
    updated = [(name, replacements.get(name, value)) for name, value in records]
    packed = b''.join(struct.pack('<16sII', name, len(value), 0) + value + bytes(-len(value) % 16)
                      for name, value in updated) + bytes(24)
    blob = bytearray(old[page:payload] + b'XNUP' + struct.pack('<I', len(packed)) + packed)
    blob += bytes(-len(blob) % 16)
    assert blob[56:60] == b'ARMd'
    struct.pack_into('<Q', blob, 16, (len(blob) + 0x1000 + 0xffff) & ~0xffff)

    start = page + kernel_size + (-kernel_size % page)
    android_ramdisk = old[start:start + android_ramdisk_size]
    header = bytearray(old[:page])
    struct.pack_into('<I', header, 8, len(blob))
    checksum = sha1()
    for chunk in (blob, android_ramdisk, b'', b''):
        checksum.update(chunk)
        checksum.update(struct.pack('<I', len(chunk)))
    header[576:608] = checksum.digest() + bytes(12)
    return bytes(header) + blob + bytes(-len(blob) % page) + android_ramdisk + bytes(-len(android_ramdisk) % page)


def install_crossy_backend(tree, binary, unity_rate_probe, readonly_host, no_frame_stamp, unity_dynamic_scale):
    libraries = tree / 'lib'
    runtime = libraries / 'libmali_metal_legacy.dylib'
    assert not runtime.exists()
    shutil.copyfile(binary, runtime)
    runtime.chmod(0o755)
    frontend = libraries / 'HakiosMetal.bundle/HakiosMetal'
    objects_dir = PROJECT / 'build/game-ca-native-probe-root-v1'
    pinned = PROJECT / 'xnu-deps/build/panvk-native/metal-frontend-native-surface-v2'
    frontend_object = objects_dir / 'NativeBridgeMetalFrontend.o'
    if readonly_host:
        candidate = pinned.with_name('metal-frontend-' + readonly_host) / frontend_object.name
        frontend_object = tree.parent / frontend_object.name
        subprocess.run(['llvm-objcopy', '--redefine-sym', '_objc_sync_enter=_scion_m_enter',
                        '--redefine-sym', '_objc_sync_exit=_scion_m_exit',
                        str(candidate), str(frontend_object)], check=True)
    objects = [pinned / 'HakiosMetalVK.o', frontend_object,
               pinned / 'hakios_metal_shown.o']
    objects += [objects_dir / (name + '.o') for name in (
        'game-metal-blit', 'game-metal-store', 'game-metal-shader-trace', 'game-metal-msl-source',
        'game-metal-function', 'game-metal-private-monitor', 'game-metal-array-bindings', 'game-metal-frame-trace')]
    if unity_rate_probe and not unity_dynamic_scale:
        objects.append(PROJECT / 'build/game-unity-target-root-v1/game-unity-target-rate.o')
    compiler = ['/usr/bin/clang++', '-target', 'arm64-apple-ios16.5',
                '--ld-path=' + str(PROJECT / 'xnu-deps/host/bin/ld64'),
                '-isysroot', '/path/to/theos/sdks/iPhoneOS16.5.sdk']
    if unity_dynamic_scale:
        rate_object = tree.parent / 'game-unity-dynamic-scale.o'
        subprocess.run([compiler[0], '-target', 'arm64-apple-ios16.5', '-isysroot', compiler[-1],
                        '-O1', '-Wall', '-Wextra', '-Werror', '-std=c++17', '-fobjc-arc',
                        '-DSCION_UNITY_DYNAMIC_SCALE', '-c',
                        str(WORKSPACE / 'tools/phone/game-unity-target-rate.mm'), '-o', str(rate_object)], check=True)
        objects.append(rate_object)
    if no_frame_stamp:
        original_trace = objects_dir / 'game-metal-frame-trace.o'
        trace = tree.parent / original_trace.name
        subprocess.run([compiler[0], '-target', 'arm64-apple-ios16.5',
                        '-isysroot', compiler[-1], '-O1', '-Wall', '-Wextra', '-Werror',
                        '-DSCION_FORCE_COMPOSITING=1', '-DSCION_PERF_TRACE=1',
                        '-DSCION_PRESENT_ORDER_TRACE=1', '-DSCION_TRANSACTION_PRESENT=1',
                        '-DSCION_NATIVE_IMPORT_TRACE=1', '-std=c++17', '-fobjc-arc',
                        '-c', str(WORKSPACE / 'tools/phone/game-metal-frame-trace.mm'), '-o', str(trace)],
                       check=True)
        objects[objects.index(original_trace)] = trace
    frameworks = ('Foundation', 'QuartzCore', 'Metal', 'IOSurface', 'IOKit', 'CoreFoundation')
    subprocess.run([*compiler, '-dynamiclib', '-o', str(frontend), *map(str, objects), str(runtime),
                    *(argument for name in frameworks for argument in ('-framework', name)), '-lobjc'], check=True)
    frontend.chmod(0o755)
    dependencies = subprocess.check_output(['llvm-objdump', '--macho', '--dylibs-used', frontend], text=True)
    assert '/redwood/lib/libmali_metal_legacy.dylib' in dependencies and 'libmetal2vulkan.dylib' not in dependencies
    return ['lib/HakiosMetal.bundle/HakiosMetal', 'lib/libmali_metal_legacy.dylib']


def install_probe(tree, binary):
    filename = tree / 'bin/direct-mali-probe'
    assert not filename.exists()
    shutil.copyfile(binary, filename)
    filename.chmod(0o755)
    with (tree / 'etc/rc.jobs').open('a') as stream:
        stream.write('/redwood/bin/direct-mali-probe &\n')
    return ['etc/rc.jobs', 'bin/direct-mali-probe']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--depth-stencil', action='store_true')
    mode.add_argument('--crossy', action='store_true')
    mode.add_argument('--compositor', action='store_true')
    parser.add_argument('--activate-compositor', action='store_true')
    parser.add_argument('--version', type=int, default=1)
    parser.add_argument('--with-probe', action='store_true', help='also run the graphics API checks in the Crossy boot')
    parser.add_argument('--panel-metrics', action='store_true', help='enable compositor and physical refresh counters')
    parser.add_argument('--store-diagnostics', action='store_true', help='capture public App Store daemon logs')
    parser.add_argument('--store-restart-probe', type=Path, help='net_test binary with the HTTPS-gated Store restart')
    parser.add_argument('--store-profile-check', action='store_true',
                        help='probe the Accounts and carrier bag URLs observed on this phone')
    parser.add_argument('--offline', action='store_true', help='disable the Wi-Fi radio for an offline comparison')
    parser.add_argument('--render-1080', action='store_true', help='compare 1080x2220 at the same aspect ratio')
    parser.add_argument('--direct-scanout', action='store_true', help='try importing the compositor scanout surface directly')
    parser.add_argument('--no-frame-stamp', action='store_true', help='omit per-frame CPU writes to the drawable')
    parser.add_argument('--pass-profile', action='store_true', help='sample pass descriptors and trace kernel job tickets')
    parser.add_argument('--early-zs', action='store_true', help='use the experimental early depth/stencil backend')
    parser.add_argument('--clip-tiles', action='store_true', help='use scissor-limited fragment job bounds')
    parser.add_argument('--cache-stats', action='store_true', help='use the backend with shader-cache hit counters')
    readonly = parser.add_mutually_exclusive_group()
    readonly.add_argument('--readonly-host', dest='readonly_host', action='store_const', const='readonly-host',
                          help='test the Scion read-only buffer fallback')
    readonly.add_argument('--readonly-host-control', dest='readonly_host', action='store_const', const='readonly-host-control',
                          help='use the same Metal frontend without the fallback')
    parser.add_argument('--unity-rate-probe', action='store_true', help='request 60 fps through the Crossy Road Unity API')
    parser.add_argument('--unity-dynamic-scale', action='store_true', help='also request a 0.75 dynamic scale in Unity')
    parser.add_argument('--return-after', type=int, help='automatic recovery return for a compositor test, in seconds')
    parser.add_argument('--webgl-probe', action='store_true', help='launch the Safari readback test against loopback')
    parser.add_argument('--webkit-metal', action='store_true', help='include WebKit in the experimental Metal clients')
    args = parser.parse_args()
    if args.version < 1:
        parser.error('--version must be positive')
    if args.store_restart_probe and not args.store_diagnostics:
        parser.error('--store-restart-probe requires --store-diagnostics')
    if args.store_profile_check and not args.store_restart_probe:
        parser.error('--store-profile-check requires the custom net_test binary')
    if args.webkit_metal and not (args.webgl_probe and args.compositor):
        parser.error('--webkit-metal requires --webgl-probe and --compositor')
    if args.return_after is not None and (not args.compositor or not 60 <= args.return_after <= 1200):
        parser.error('--return-after requires --compositor and a value from 60 to 1200')
    if args.with_probe and not args.crossy:
        parser.error('--with-probe requires --crossy')
    if args.unity_rate_probe and not (args.crossy or args.compositor):
        parser.error('--unity-rate-probe needs a Crossy Road build')
    if args.unity_dynamic_scale and not args.unity_rate_probe:
        parser.error('--unity-dynamic-scale requires --unity-rate-probe')
    if args.activate_compositor and not args.compositor:
        parser.error('--activate-compositor needs --compositor')
    suffix = '-depth-stencil' if args.depth_stencil else ''
    app_backend = args.crossy or args.compositor
    if args.early_zs and not app_backend:
        parser.error('--early-zs requires --crossy or --compositor')
    if args.clip_tiles and not app_backend:
        parser.error('--clip-tiles requires --crossy or --compositor')
    if args.pass_profile and not (args.compositor and args.offline and not args.panel_metrics):
        parser.error('--pass-profile requires --compositor --offline and uses the panel metrics argument space')
    if args.no_frame_stamp and not app_backend:
        parser.error('--no-frame-stamp requires --crossy or --compositor')
    if args.readonly_host and not app_backend:
        parser.error('--readonly-host requires --crossy or --compositor')
    label = ('direct-mali-compositor' if args.compositor else
             'direct-mali-crossy' if args.crossy else 'direct-mali-probe' + suffix)
    build = PROJECT / ('build/' + label + '-2b35003' + (f'-v{args.version}' if args.version > 1 else ''))
    base = PROJECT / 'build/game-native-forward-root-v1'
    assert digest(base / 'root.apfs') == EXPECTED_ROOT
    boot_profile = json.loads((BASE / 'manifest.json').read_text())
    old_boot = BASE / boot_profile['file']
    assert digest(old_boot) == boot_profile['sha256'] == EXPECTED_BOOT
    driver_suffix = '-depth-stencil-legacy' if app_backend else suffix
    if args.pass_profile:
        driver_suffix += '-profile'
    if args.early_zs:
        driver_suffix += '-early-zs'
    if args.clip_tiles:
        driver_suffix += '-clip-tiles'
    if args.cache_stats:
        driver_suffix += '-cache-stats'
    driver = json.loads((ARTIFACTS / ('ios-build-star2lte' + driver_suffix + '.json')).read_text())
    binary = ARTIFACTS / (driver['file'] if app_backend else 'direct-mali-probe' + suffix)
    binary_hash = driver['sha256' if app_backend else 'probe_sha256']
    assert digest(binary) == binary_hash
    tree = build / 'tree'
    metal_clients = ['backboardd', 'CrossyRoad'] if args.compositor else ['CrossyRoad']
    if args.webkit_metal:
        metal_clients.extend(['MobileSafari', 'com.apple.WebKit.GPU', 'com.apple.WebKit.WebContent'])
    shutil.copytree(base / 'tree', tree, symlinks=True)
    if app_backend:
        changed = install_crossy_backend(tree, binary, args.unity_rate_probe, args.readonly_host,
                                         args.no_frame_stamp, args.unity_dynamic_scale)
        if args.compositor:
            clients = tree / 'lib/HakiosMetal.clients'
            clients.write_text('\n'.join(metal_clients) + '\n')
            changed.append('lib/HakiosMetal.clients')
            with (tree / 'etc/rc.jobs').open('a') as stream:
                stream.write('/bin/ls -l /System/Library/Frameworks/QuartzCore.framework/default.metallib\n')
            changed.append('etc/rc.jobs')
        if args.with_probe:
            probe = ARTIFACTS / 'direct-mali-probe-depth-stencil-legacy'
            assert digest(probe) == driver['probe_sha256']
            changed += install_probe(tree, probe)
    else:
        changed = install_probe(tree, binary)
    base_tree = base / 'tree'
    if args.webgl_probe:
        executable = tree / 'bin/webgl-loopback'
        subprocess.run(['/usr/bin/clang', '-target', 'arm64-apple-ios16.5',
                        '--ld-path=' + str(PROJECT / 'xnu-deps/host/bin/ld64'),
                        '-isysroot', '/path/to/theos/sdks/iPhoneOS16.5.sdk', '-O2',
                        '-framework', 'Foundation', '-o', executable,
                        WORKSPACE / 'tools/phone/webgl-loopback.m'], check=True)
        shutil.copyfile(WORKSPACE / 'tools/webgl-diagnostic.html', tree / 'etc/webgl-diagnostic.html')
        with (tree / 'etc/rc.jobs').open('a') as stream:
            stream.write('/redwood/bin/webgl-loopback &\n')
        changed = sorted(set(changed) | {'bin/webgl-loopback', 'etc/webgl-diagnostic.html', 'etc/rc.jobs'})
        if args.webkit_metal:
            subprocess.run(['/usr/bin/clang', '-target', 'arm64-apple-ios16.5',
                            '--ld-path=' + str(PROJECT / 'xnu-deps/host/bin/ld64'),
                            '-isysroot', '/path/to/theos/sdks/iPhoneOS16.5.sdk', '-dynamiclib',
                            '-framework', 'Metal', '-framework', 'Foundation', '-framework', 'IOKit',
                            '-o', tree / 'lib/w',
                            WORKSPACE / 'tools/phone/webkit-metal-discovery.m'], check=True)
            conf = tree / 'etc/inject.conf'
            lines = conf.read_text().splitlines()
            display = next(i for i, line in enumerate(lines) if line.startswith('/redwood/lib/d '))
            # These apps do not run in this probe. Keep the existing Safari and compositor hooks.
            library, *clients = lines[display].split()
            clients = [client for client in clients if client not in {'iSH', 'Filza', 'IPAInstaller'}]
            lines[display] = ' '.join([library + ':/redwood/lib/w', *clients])
            injection = '\n'.join(lines)
            assert len(injection.encode('ascii')) < 512
            conf.write_text(injection + '\n')
            changed += ['lib/w', 'etc/inject.conf']
    if args.store_diagnostics:
        assert (tree / 'bin/net_test').is_file(), 'store diagnostics need the Darwin network probe'
        steps = ['reach', 'bag.itunes.apple.com',
                 'fetch', 'https://bag.itunes.apple.com/bag.xml',
                 'reach', 'init.itunes.apple.com',
                 'fetch', 'https://init.itunes.apple.com/bag.xml?ix=6&os=16']
        if args.store_restart_probe:
            shutil.copyfile(args.store_restart_probe, tree / 'bin/net_test')
            changed.append('bin/net_test')
            steps = ['store-profile-check' if args.store_profile_check else 'store-restart-after-https']
        schedule = tree / 'LaunchDaemons/com.hakios.store-network-test.plist'
        schedule.write_bytes(plistlib.dumps({
            'Label': 'com.hakios.store-network-test',
            'ProgramArguments': ['/redwood/bin/net_test', 'waitaddr', 'en0', '90', 'wait', '10', *steps],
            'RunAtLoad': True,
            'StandardOutPath': '/dev/console',
            'StandardErrorPath': '/dev/console',
        }))
        changed.append(str(schedule.relative_to(tree)))
        for daemon in ('appstored', 'amsaccountsd', 'itunesstored'):
            path = tree / 'LaunchDaemons' / f'com.apple.{daemon}.plist'
            job = plistlib.loads(path.read_bytes())
            job.setdefault('EnvironmentVariables', {}).update(
                OS_ACTIVITY_DT_MODE='YES', OS_ACTIVITY_MODE='info')
            job['StandardErrorPath'] = '/dev/console'
            path.write_bytes(plistlib.dumps(job, sort_keys=False))
            changed.append(str(path.relative_to(tree)))
    actual = []
    for path in tree.rglob('*'):
        if path.is_file() and not path.is_symlink():
            relative = path.relative_to(tree)
            other = base_tree / relative
            if not other.is_file() or digest(path) != digest(other):
                actual.append(str(relative))
    assert sorted(actual) == sorted(changed)
    root = build / 'root.apfs'
    spec = 'redwood=' + str(tree)
    subprocess.run(['python3', 'tools/apfs/mkapfs.py', '-z', '--plain', 'fw', '-o', str(root), spec],
                   cwd=PROJECT, check=True)
    subprocess.run(['bash', 'tools/apfs/check-image.sh', str(root), spec], cwd=PROJECT, check=True)
    cmdline = boot_profile['cmdline']
    if args.render_1080:
        assert cmdline.split().count('fbwidth=1188') == cmdline.split().count('fbheight=2442') == 1
        cmdline = cmdline.replace('fbwidth=1188 fbheight=2442', 'fbwidth=1080 fbheight=2220', 1)
    if args.offline:
        assert cmdline.split().count('wifi=1') == cmdline.split().count('wifi_pcie=6') == 1
        pcie = ' fb_zc=1 ' if args.direct_scanout else ' wifi_pcie=0 '
        cmdline = cmdline.replace(' wifi=1 ', ' ', 1).replace(' wifi_pcie=6 ', pcie, 1)
    elif args.direct_scanout:
        cmdline += ' fb_zc=1'
    if args.panel_metrics or args.activate_compositor:
        flags = ' '.join(flag for enabled, flag in (
            (args.panel_metrics, 'fps_log=1'), (args.activate_compositor, 'camtl=1')) if enabled)
        assert cmdline.split().count('glhash=1') == 1
        cmdline = cmdline.replace('glhash=1', flags, 1)
    if args.activate_compositor and args.panel_metrics and not args.offline:
        # Reserve boot-argument space for panel metrics with Wi-Fi enabled.
        # glenv is consumed by the EAGL bridge, outside this Metal measurement.
        assert cmdline.split().count('glenv=HMC=1') == 1
        cmdline = cmdline.replace(' glenv=HMC=1', '', 1)
    if args.compositor:
        assert cmdline.split().count('loader_return_after=0') == 1
        cmdline = cmdline.replace('loader_return_after=0 ', f'loader_return_after={args.return_after or 180} ', 1)
    if args.pass_profile:
        cmdline += ' mali_trace=1'
    # The loader allows 608 bytes including its own prefix and the terminator.
    assert boot_profile['loader_cmdline_upper_bound'] + len(cmdline) - len(boot_profile['cmdline']) <= 608
    new_cmdline = cmdline if cmdline != boot_profile['cmdline'] else None
    boot = repack_boot(old_boot.read_bytes(), root.read_bytes(), new_cmdline)
    assert len(boot) % 2048 == 0 and len(boot) < 57671680
    dest = WORKSPACE / ('artifacts/star2lte-ios-' + label + f'-v{args.version}')
    dest.mkdir(exist_ok=False)
    image = dest / (dest.name + '.img')
    image.write_bytes(boot)
    report = dict(file=image.name, sha256=sha256(boot).hexdigest(), bytes=len(boot),
                  ramdisk_sha256=digest(root), kernel_sha256=boot_profile['kernel_sha256'],
                  base_image_sha256=EXPECTED_BOOT, binary_sha256=binary_hash,
                  cmdline=cmdline,
                  source_commit=driver['source_commit'], hardware_tested=False,
                  changed_xnup_entries=['ramdisk', 'cmdline'] if new_cmdline else ['ramdisk'],
                  changed_files=changed,
                  contains_password=False, contains_ipa_package=False, never_publish=True)
    if app_backend:
        report['inflight_limit'] = driver.get('inflight_limit', 8)
        if args.unity_rate_probe:
            report['unity_rate_probe'] = True
        if args.unity_dynamic_scale:
            report['unity_dynamic_scale_requested'] = 0.75
        if 'backend_upstream_commit' in driver:
            report['backend_upstream_commit'] = driver['backend_upstream_commit']
        report['metal_clients'] = metal_clients
        if args.pass_profile:
            report['sampled_pass_profile'] = driver['sampled_pass_profile']
        if args.early_zs:
            report['early_zs'] = driver['early_zs']
        if args.clip_tiles:
            report['clip_tiles'] = driver['clip_tiles']
        if args.no_frame_stamp:
            report['cpu_drawable_stamp'] = False
        if args.readonly_host:
            report['metal_frontend_variant'] = args.readonly_host
            report['metal_frontend_sha256'] = digest(tree / 'lib/HakiosMetal.bundle/HakiosMetal')
        if args.with_probe:
            report['probe_sha256'] = driver['probe_sha256']
    (dest / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()
