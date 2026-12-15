# ASTRA Router Nano 0.1 — NET-004/005

**EXPERIMENTAL / NOT FLASH APPROVED.** This package is a source preparation, build and static validation kit, not a compiled firmware or a safe-to-flash release. No router changes are performed by these scripts. Physical device is not verified. Do not run TFTP recovery on an unverified V5 bootloader.

## Target and decisions

- Exactly TP-Link TL-WR840N(RU) V5.0 (TL_WR840N-V5_RU board profile, HWREV 0x283), MT7628, 4 MiB flash, 2.4 GHz. Owner-reported label and v0283.0 stock software identify the RU target; exact stock Build and recovery verification remain required. Earlier non-RU (HWREV 0x1) candidates are NOT suitable and must not be flashed.
- Firmware source: `TW641/padavan-ng` commit `44e2dab65eb2ad78bea78a2adce7040fd8a3d22a` (18 July 2026).
- Reviewed builder: `TW641/padavan-builder-workflow` commit `e7f0b27663180a364d8f2394c3a52e9268f79df1`; not executed or used as a dependency.
- CAKE and FQ are experimental alternatives, both include IFB, tc, HTB/TBF, FQ-CoDel and Dropbear. FQ uses HTB (or TBF) for rate shaping; fq_codel alone is not a rate limiter.
- Retain IPv6, NAT/firewall, DHCP/DNS, vendor Wi-Fi driver. Disable optional features listed in board template, extra translations, IPSet, OpenSSH, VPN/proxy add-ons and shortcut forwarding. Other board-specific kernel flags remain unchanged.
- Default hardware NAT mode changed to **2** (disabled, per `is_hwnat_allow()`), UPnP off; WAN administration remains off, firewall enabled, SSH service disabled until configured. Build does not inject user credentials. Stock upstream default credentials are not suitable for production: first boot must be isolated, change admin/Wi-Fi passwords and inspect WAN exposure BEFORE connecting WAN.
- Conservative file limit: **0x3B0000 = 3,866,624 bytes = 3776 KiB**. TP-Link mktplinkfw2 4Mmtk header declares 0x3D0000; actual image and segment ranges must fit the smaller Padavan Firmware partition. Header length and actual device layout/stock updater semantics still need physical validation.
- Do not change bootloader, Factory/calibration, Storage/Config offsets. Do not generate/publish bootloader images. No flash operation, no automatic deployment.

## Build (Linux x86_64, not ARM Termux)

Upload contents (including hidden `.github/workflows/nano.yml`) to a **separate** GitHub repository of your choice; enable Actions and manually run `ASTRA Router Nano - experimental compile`. Both profiles run independently on Ubuntu 22.04. Do not add secrets. The CI token only needs repository read permission. It compiles the pinned toolchain source rather than downloading an unverified `latest` toolchain archive. Host apt packages and upstream external source downloads are not fully pinned; this is not a reproducible build guarantee.

Alternatively on prepared x86_64 Ubuntu 22.04: install dependencies from the workflow and run `./build.sh cake` or `./build.sh fq`. Each needs an empty work/output path. The old toolchain and kernel may fail against modern host packages. If CI fails, save logs and report; do not substitute other boards or silently weaken checks. Do not build on the Redmi.

## Local verification

`python3 -m unittest -v test_nano` checks synthetic cases only. `bash -n build.sh` checks syntax. `nano.py prepare` refuses a dirty/mismatched checkout or incorrect source blob/board. `nano.py verify` checks final build and kernel flags, expected rootfs binaries, MIPS tc, one .bin candidate, TP-Link header hardware fields, bootloader absence, actual segment bounds, SquashFS magic, legacy header MD5, SHA-256 and strict size ceiling. MD5 is only a legacy format integrity check, not an authenticity or security proof. The static verifier does not prove firmware completeness or safety. Failed checks produce no candidate artifact. Only experimental `.bin` and metadata are exported; no release is published. If successful, report actual sizes, SHA-256, CI run links and configs.

## Physical acceptance gates (not executed)

1. Exact label/revision/region; ISP connection type and current stock firmware; config backup stored securely; official matching stock image SHA-256. Establish documented recovery specific to actual bootloader with wired client and stable power. Original V5 OpenWrt support commit warns that some stock bootloaders' TFTP recovery can brick 4 MiB devices; do NOT assume recovery works. If recovery cannot be established without hardware repair, do not risk the only router.
2. Security gate: Linux 3.4 is end-of-life. Audit backported kernel/userland fixes, exposed services, provenance, default credentials, and upstream maintenance. Neither variant is approved as an Internet edge device. Do not connect an experimental image to WAN until this is resolved.
3. If both gates pass and a qualified operator approves: isolated first boot, LAN/Wi-Fi, DHCP, DNS, NAT, firewall, WAN/ISP mode, WPA2 AES, actual MTD layout, admin password and recovery. `runtime-probe.sh` is read-only and can be used from local SSH only after configuring it. Review/redact logs before sharing. Do not upload passwords, public IP or MAC addresses unnecessarily.
4. SQM: confirm no hardware/software forwarding bypass; actual WAN/PPPoE interface, IPv4/IPv6 route and IFB behavior. Check queue counters rise with actual test traffic both directions; CAKE rate limiter or HTB+FQ-CoDel. No automated tc apply script supplied because interface and existing queues are unknown. Apply reversible trials with a local wired connection only.
5. Compare stock/CAKE/FQ at same position, Wi-Fi channel, WAN rates, test endpoint, client and load. Three runs per phase: idle, saturated download, saturated upload, both directions, simultaneous Minecraft traffic. Measure throughput, median and p95/p99 latency, loss, CPU/softirq, free memory, link uptime. Initial trial rates based on prior 20.5/23.5 Mbps measurements: 18.5 Mbps down and 21 Mbps up (~90%); recalibrate using repeated measured line capacity, not nominal plan. FQ alternative uses shaping as well. Choose best sustained results, not algorithm name. Target p95 loaded increase <=20 ms when achievable, 0 disconnects, >=85% of baseline throughput, no sustained CPU saturation/OOM/reboots, then 24-hour soak and real remote-player trials. Targets are proposed engineering thresholds, not measured performance.

## Sources

- https://github.com/TW641/padavan-ng/tree/44e2dab65eb2ad78bea78a2adce7040fd8a3d22a
- https://github.com/TW641/padavan-builder-workflow/tree/e7f0b27663180a364d8f2394c3a52e9268f79df1
- https://github.com/openwrt/openwrt/commit/d0ef27594a8d9156e6748e890229d2daa32465fd
- https://www.kernel.org/releases.html
- https://openwrt.org/docs/guide-user/network/traffic-shaping/sqm
