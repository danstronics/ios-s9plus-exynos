set -eu
source_dir='/path/to/development-workspace/sources/scion-metal-upstream/xnuloader'
build_dir=/path/to/scion-build/build/sboot-ios27-llvm
mkdir -p "$build_dir/xnuloader"
tar -C "$source_dir" --exclude=sboot/out -cf - sboot | tar -C "$build_dir/xnuloader" -xf -
LLVM=1 sh "$build_dir/xnuloader/sboot/build.sh"
sha256sum "$build_dir/xnuloader/sboot/out/xnu_boot.Image"
