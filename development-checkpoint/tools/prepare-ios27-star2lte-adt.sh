set -eu
ws='/path/to/development-workspace'
dir="$ws/artifacts/star2lte-ios27-inputs-private/24B156__iPhone12,1"
cd "$dir"
python3 - <<'PY'
import hashlib
from pathlib import Path
import plistlib
manifest=plistlib.loads(Path("BuildManifest.plist").read_bytes())
assert manifest["ProductBuildVersion"]=="24B156"
assert "iPhone12,1" in manifest["SupportedProductTypes"]
identity=next(i for i in manifest["BuildIdentities"] if i["Info"]["DeviceClass"]=="n104ap" and i["Info"]["RestoreBehavior"]=="Erase")
entry=identity["Manifest"]["DeviceTree"]
raw=Path("DeviceTree.n104ap.im4p").read_bytes()
want=entry["Digest"]
digest={20:hashlib.sha1,32:hashlib.sha256,48:hashlib.sha384}[len(want)]
assert digest(raw).digest()==want
print("Apple BuildManifest device tree digest verified for iPhone12,1 / 24B156")
PY
ipsw img4 im4p extract DeviceTree.n104ap.im4p -o n104ap.adt
python3 "$ws/sources/scion-metal-upstream/tools/ios27/mkadt_starlte.py" --board star2lte --big --bank2 --bank2-mb 1536 --iphone11 n104ap.adt --canvas 828x1702 star2lte-base.adt
sha256sum n104ap.adt star2lte-base.adt
