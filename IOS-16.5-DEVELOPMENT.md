# iOS 16.5 development checkpoint

The original reproducible input profile and TWRP package remain documented in [INSTALL.md](INSTALL.md). Later S9+ experiments used a private BOOT and a separate data volume. The patches in this checkpoint are source references for those experiments.

| Area | Measured on Galaxy S9+ Exynos | Remaining work |
| --- | --- | --- |
| Metal via Vulkan | Crossy Road rendered 3D through the Metal/PanVK path with native IOSurface imports and explicit presentation. | Qualify frame pacing, memory use and app compatibility across longer runs. |
| Direct Mali Metal | Separate experimental backend drove the compositor and a selected game on the Mali-G72. | Qualify other Metal clients, the remaining shader and surface cases, and sustained frame timing. |
| Persistent shader cache | In a warm compositor run, counters reached 219 hits and three compilations. The preceding sample reached 202 hits before any compilation. A separate boot reached 138 hits and zero compilations. | Test cache invalidation across versions, bound disk use, and correlate cold misses with frame times. |
| Wi-Fi | The test handset joined Wi-Fi. Two public Apple bag endpoints returned HTTP 200 from iOS. | Qualify sleep and reconnect over longer runs. |
| App Store | The Apps tab still showed “Cannot Connect” after the client and appstored restarted on a functional HTTPS connection. The independent probe received HTTP 400 for two bag URLs observed in daemon logs. itunesstored separately reported an Anisette error while preparing a registration request. | Establish why the real catalog request fails and verify account sign-in, downloads and launch of App Store apps. |
| Recovery | Temporary BOOT trials were rolled back to the pinned iOS development baseline. BOOT and the original TWRP RECOVERY were verified after restoration. | Qualify a device-specific public installer for this newer development baseline. |

The cache counters count shader lookups and compiles. They do not measure displayed FPS.

## Code and credits

- The [direct Mali Metal patch](metal-wip/scion-direct-mali-2b35003.patch) applies to Scion's revision `2b350039e3c0f7a5239b6f950cb33f4576a167e0`. It includes the local Mali-G72 worktree changes. The [Store diagnostics patch](metal-wip/scion-store-diagnostics.patch) applies to the Scion worktree at revision `73f01d635efcd74272d0b85310fd3d9e1fb49892`.
- Kernel, device and graphics work builds on [@Scion-Project](https://github.com/Scion-Project), [@oosexgang](https://github.com/oosexgang), [@UniXNU](https://github.com/UniXNU), [@steelbrain](https://github.com/steelbrain), [Project Silicium](https://github.com/Project-Silicium) and the [Mesa Panfrost/PanVK contributors](https://gitlab.freedesktop.org/mesa/mesa). See [SOURCES.md](SOURCES.md) for the component pins.
- Related ports studied during development include the Galaxy S20 [Jesvi-iOS by @jesvi-eulah](https://github.com/jesvi-eulah/Jesvi-iOS), the Galaxy S20+ [y2sios by @stormtroopxyz](https://github.com/stormtroopxyz/y2sios), and the [Switch port by @brunostjohn](https://github.com/brunostjohn/ios-on-switch-lmao).

Device images, account data, network settings, Apple userspace, APK contents, game binaries and private hardware logs are excluded from this checkpoint.
