"""Generate AArch64 forwarding entries for the unchanged parts of the iOS 16.5 ABI."""
import importlib.util
from pathlib import Path
import re
import sys


ADAPTED = {
    'nmb_device_open', 'nmb_device_shader_cache_stats',
    'nmb_render_pipeline_new', 'nmb_render_pipeline_new_with_options', 'nmb_binary_archive_add_render',
    'nmb_compute_pipeline_new_with_descriptor', 'nmb_binary_archive_add_compute_descriptor',
}
LAYOUTS = ('NmbShaderCacheStats', 'NmbRenderPipelineDescriptor', 'NmbComputePipelineDescriptor')


def main():
    generator, old, current, out = map(Path, sys.argv[1:])
    spec = importlib.util.spec_from_file_location('scion_gen_stubs', generator)
    abi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(abi)
    previous = {name: (ret, args) for ret, name, args in abi.prototypes(old)}
    latest = {name: (ret, args) for ret, name, args in abi.prototypes(current)}
    definitions = {}
    for header in (old, current):
        definitions[header] = dict(re.findall(r'(?:struct|enum) (Nmb\w+)\s*\{(.*?)\};',
                                               header.read_text(), re.S))
    for name in definitions[old].keys() & definitions[current].keys() - set(LAYOUTS):
        first, second = (definitions[header][name] for header in (old, current))
        clean = lambda text: re.sub(r'\s+|/\*.*?\*/|//[^\n]*', '', text, flags=re.S)
        if clean(first) != clean(second):
            raise SystemExit(f'Unreviewed layout change in {name}')
    (out / 'legacy-layouts.h').write_text('\n'.join(
        'struct Legacy' + name[3:] + ' {' + definitions[old][name] + '};\n' for name in LAYOUTS))
    assembly = ['.text', '.p2align 2']
    for name in sorted(previous.keys() & latest.keys() - ADAPTED):
        if previous[name] != latest[name]:
            raise SystemExit(f'Unreviewed ABI change in {name}: {previous[name]} != {latest[name]}')
        assembly.extend((f'.globl _{name}', f'_{name}:', f'  b _mmd_{name[4:]}'))
    (out / 'legacy-forwarders.s').write_text('\n'.join(assembly) + '\n')
    (out / 'legacy-symbols.txt').write_text(''.join(f'_{name}\n' for name in sorted(previous)))


if __name__ == '__main__':
    main()
