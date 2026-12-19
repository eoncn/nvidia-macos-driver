# HDR10 signalling and Metal EDR on one RTX 3070

The monitor already identified HDR10 on the V5 build. Its on-screen display stayed in HDR
on V6. The difference appeared **when an app asked for extended dynamic range**.

These measurements came from two local builds based on driver 3.4.1, on macOS 15.8.1
(24H32), an RTX 3070 and one 27M2U-D over DisplayPort at 3840 × 2160, 60 Hz.
The source here ports the framebuffer experiment to upstream `9b26f25`. The port has
been compiled and tested on the host. It has not been booted. The original setup also
logged NVKMS diagnostics in NVRM. This branch omits that logging patch.

## What changed

* [V5 baseline](https://github.com/eoncn/nvidia-macos-driver/commit/6a9f0b57fa0fd38ba503bb5683fa2ba7379f5bb5) includes the experimental 4K modes, the HDR10 modeset fix, RGB10 pixel descriptions and connection depth queries. The modeset fix retains its original experimental guard in this branch.
* [V6 change](https://github.com/eoncn/nvidia-macos-driver/commit/d4c16d6d60e4e59204cfc8bf4f6bed4d5349f114) adds a framebuffer personality and a probe. The concrete class `NVRMAMDCompatFramebuffer` inherits from `NVRMNVDAFramebuffer`. On this OS build, WindowServer changed from `force8BPC=YES` to `NO` and the display kept its RTX Metal device. The PCI identity and accelerator stayed unchanged.

This tests a class-name policy hypothesis from [the discussion in #341](https://github.com/nullmoth/nvidia-macos-driver/issues/341#issuecomment-6347896760). A different name may also affect unrelated display policy. See [upstream HDR tracking](https://github.com/nullmoth/nvidia-macos-driver/issues/30).

## Measurements from the original builds

| Build and stimulus | Peak current EDR | l10r input delta | 30-bit write delta |
| --- | ---: | ---: | ---: |
| V5, FP16 requesting EDR | 1.000 | 0 | 0 |
| V6, plain FP16 | 1.000 | 0 | 0 |
| V6, FP16 requesting EDR | 5.536 | 54 | 54 |
| V6, AVPlayer 10-bit SDR | 1.000 | 0 | 0 |
| V6, AVPlayer HDR10 | 5.536 | 221 | 221 |

The matched local clips used the same grayscale pattern, HEVC Main 10, 640 × 180,
30 fps and four seconds. The SDR clip used BT.709. The HDR10 clip used BT.2020,
PQ and static metadata. Current EDR returned to 1.0 after playback.

EDR is the system-reported relative maximum. Driver counters cover the whole desktop
and count operations. CoreGraphics still reported an 8-bit desktop, and AVPlayer
reported HDR playback eligibility as false. Physical link depth, luminance, color
accuracy and protected playback remain unverified.

## Scope and risks

This is a source experiment. A mismatched kernel driver can cause a black screen,
break acceleration or prevent login. The matching logic is intentionally narrow.

* The compatibility probe checks NVIDIA `10de:2484`, subsystem `7377:120b` and head 0.
  It runs before EDID arrives. Head 0 does not establish the display model or topology.
* The experiment requires `nvfb=1`, `nvfbhdr=1`, `nvfb10bit=1` and `nvfb30bitexp=1`.
  With the other probe checks satisfied, leaving `nvfb6compat` unset selects the subclass.
  Setting it to zero selects the original class while keeping the earlier experiment available.
  The earlier mode changes have separate guards.
* The preferred depth still depends on the tested 4K60 timing and mode ID.
  The connection depth reply checks the monitor model. Hot-plugging, sleep, multiple
  heads, DSC, other boards and other macOS releases need independent tests.

## Replaying the checks

Run from the repository root on a Mac with the Xcode command line tools.
The host tests use synthetic inputs and do not install or load a driver.

```sh
python3 tools/run_all_tests.py test_fb_hdr test_hdr2_probe test_hdr30_local test_hdr5_depths test_hdr6_compat test_nvrmfb_hotplug_lifecycle test_nvrmfb_cursor_scale
```

[The original Metal probe](../tools/hdr_edr_probe.m) checks its own textures and
samples the desktop counters. It requires one 27M2U-D and the driver counters. On the
original setup, the window run displayed a small grayscale ramp and sampled
`NSScreen.maximumExtendedDynamicRangeColorComponentValue`. Texture readback alone
cannot establish what reaches the monitor.

```sh
xcrun clang -O2 -fobjc-arc -Wall -Wextra -Werror tools/hdr_edr_probe.m \
    -framework AppKit -framework Metal -framework QuartzCore -framework IOSurface \
    -o "$TMPDIR/hdr-edr-probe"
"$TMPDIR/hdr-edr-probe" --offscreen
"$TMPDIR/hdr-edr-probe" --window
```

Code and test preparation used OpenAI Codex. The measurements above come from the original machine.
