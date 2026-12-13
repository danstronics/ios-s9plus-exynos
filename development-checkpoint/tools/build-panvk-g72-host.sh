set -eu
base=/path/to/scion-build/xnu-deps/build/panvk-native
out=/path/to/scion-build/build/panvk-g72-host
export PATH="$base/build-host-tools/src/compiler/clc:$base/build-host-tools/src/compiler/spirv:$base/build-host-tools/src/panfrost/clc:/path/to/scion-build/build/mali-drmshim/venv/bin:$PATH"
meson setup "$out" "$base/mesa-26.2.6" \
    -Dplatforms= -Dgallium-drivers= -Dvulkan-drivers=panfrost -Dtools=drm-shim \
    -Dglx=disabled -Degl=disabled -Dgbm=disabled -Dllvm=disabled -Dxmlconfig=disabled \
    -Dmesa-clc=system -Dprecomp-compiler=system -Dvideo-codecs= -Dbuildtype=release
ninja -C "$out" -j4 src/panfrost/vulkan/libvulkan_panfrost.so src/panfrost/drm-shim/libpanfrost_noop_drm_shim.so
