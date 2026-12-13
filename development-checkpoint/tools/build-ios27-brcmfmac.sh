set -eu
ws='/path/to/development-workspace'
scion="$ws/sources/scion-metal-upstream"
home_build=/path/to/scion-build
stage="$home_build/build/ios27-brcmfmac"
previous="$home_build/xnu-deps/build/brcmfmac"
pinned="$home_build/build/xnu-ios27-board-audit"
mkdir -p "$stage/tools" "$stage/wifi" "$stage/kernel/bsd/sys" "$stage/xnu-deps/build/ath11k" "$stage/xnu-deps/host/bin"
cp "$scion/tools/mk-brcmfmac.sh" "$scion/tools/fetch-archive.sh" "$stage/tools/"
cp -a "$scion/wifi/lx" "$stage/wifi/"
for header in hakios.lx.h hakios.sta.h; do git -C "$pinned" show "FETCH_HEAD:bsd/sys/$header" > "$stage/kernel/bsd/sys/$header"; done
printf 'XNU_SRC=%s/kernel\n' "$stage" > "$stage/xnu-env.sh"
for archive in "$previous"/*.tar.xz "$previous"/*.txz; do
    [ -f "$archive" ] || continue
    ln -sf "$archive" "$stage/xnu-deps/build/ath11k/$(basename "$archive")"
done
ln -sf "$home_build/xnu-deps/host/bin/ld64" "$stage/xnu-deps/host/bin/ld64"
bash "$stage/tools/mk-brcmfmac.sh"
sha256sum "$stage/xnu-deps/build/brcmfmac/out/brcmfmac.o"
