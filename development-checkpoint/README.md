# Galaxy S9+ development checkpoint

The [iOS 16.5 checkpoint](../IOS-16.5-DEVELOPMENT.md) records the Metal, cache, Wi-Fi and App Store results. [INSTALL.md](../INSTALL.md) describes the published GLES installer and its exact input requirements.

| Patch | Base | Scope |
| --- | --- | --- |
| [iOS 16.5 runtime](scion-ios165-runtime.patch) | Scion's [XNU kernel worktree](https://github.com/Scion-Project/hackios-xnu-kernel) at `73f01d635efcd74272d0b85310fd3d9e1fb49892` | Local loader, memory, display, Metal, storage and diagnostics changes. Includes experiments from different test builds. |
| [iOS 27 star2lte](scion-ios27-star2lte.patch) | [Scion kernel](https://github.com/Scion-Project/scion-kernel) at `2b350039e3c0f7a5239b6f950cb33f4576a167e0` | S9+ ADT and RAM exclusions, BOOT packaging, WSL loader build, recovery probe and Metal journal. |

Use separate checkouts at the stated commits and check each patch with `git apply --check` before applying it. The direct Mali backend remains in [metal-wip](../metal-wip/). The [tools](tools/) retain the local build and test commands with placeholder paths for the workspace, build tree and SDK. Several expect generated files and historical intermediate builds from the local development tree.

## What was measured

- The iOS 27 loader compiled in WSL. An offline packaging trial preserved the SM-G965F Samsung DTBH and placed the test payload at the expected offset. The timed recovery probe was built and packaged. Hardware execution is unverified.
- The iPhone 11 iOS 27.2.1 restore manifest verified the donor ADT. The generated S9+ ADT uses seven extra RAM ranges, checked against live TWRP RAM and the 13 known reservations.
- PanVK on WSL with the measured G72 revision and 18-core mask compiled synthetic compute and graphics pipelines. Separate processes reused the caches with pipeline compilation forbidden. The empty-cache and mismatched-GPU controls required compilation. Compatibility with the iOS driver and real compositor pipelines remains open.
- BCM4361 firmware from the test handset passed the offline staging check. The Wi-Fi object compiled against the pinned XNU headers. Kernel linkage, radio operation, app installation and App Store on iOS 27 remain unverified.

The offline cache work follows the approach of [@brunostjohn's Switch OLED port](https://github.com/brunostjohn/ios-on-switch-lmao) using observed pipeline inputs and a GPU-specific compiler. Sources and related Exynos work are credited in [SOURCES.md](../SOURCES.md) and the [16.5 checkpoint](../IOS-16.5-DEVELOPMENT.md).

Keep the handset's private partition backups and original device inputs in a local backup. The Git repository carries source and notes. A fresh clone alone cannot restore the handset or reproduce the private test images.
