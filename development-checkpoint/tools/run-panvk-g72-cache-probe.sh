set -eu
ws='/path/to/development-workspace'
base=/path/to/scion-build/xnu-deps/build/panvk-native
out=/path/to/scion-build/build/panvk-g72-host
spirv-as --target-env vulkan1.1 "$ws/tools/tmp/panvk-g72-cache-probe.spvasm" -o "$out/probe.spv"
spirv-val --target-env vulkan1.1 "$out/probe.spv"
for stage in vertex fragment; do
    spirv-as --target-env vulkan1.1 "$ws/tools/tmp/panvk-g72-cache-$stage.spvasm" -o "$out/probe-$stage.spv"
    spirv-val --target-env vulkan1.1 "$out/probe-$stage.spv"
done
cc -Wall -Wextra -Werror -I"$base/mesa-26.2.6/include" "$ws/tools/tmp/panvk-g72-cache-probe.c" -l:libvulkan.so.1 -o "$out/cache-probe"
printf '{"file_format_version":"1.0.0","ICD":{"library_path":"%s","api_version":"1.1.0"}}\n' "$out/src/panfrost/vulkan/libvulkan_panfrost.so" > "$out/probe-icd.json"
test -s "$out/src/panfrost/vulkan/libvulkan_panfrost.so"
test -s "$out/src/panfrost/drm-shim/libpanfrost_noop_drm_shim.so"
probe() {
    PAN_GPU_ID=6221 PAN_SHADER_PRESENT=5771777 PAN_GPU_REVISION=10 \
        PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1 MESA_SHADER_CACHE_DISABLE=true \
        VK_DRIVER_FILES="$out/probe-icd.json" LD_PRELOAD="$out/src/panfrost/drm-shim/libpanfrost_noop_drm_shim.so" \
        "$out/cache-probe" "$@"
}
for mode in write cold warm; do
    echo "compute $mode"
    probe "$out/probe.spv" "$mode" "$out/probe-cache.bin"
    echo "graphics $mode"
    probe "$out/probe-vertex.spv" "$mode" "$out/probe-graphics-cache.bin" "$out/probe-fragment.spv"
done
