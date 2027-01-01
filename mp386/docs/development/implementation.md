# Implementation and validation reference

This developer record preserves the port implementation notes. For operating instructions, read the [port manual](../../README.md). Versioned observations below describe their recorded configuration, not every later build.

# Mitsubishi MP386/25

Version 0.3.0 uses the shared PIO0–4 service with automatic mode selection and restoration after channel reset. The current port ceiling is4. The generic path retains host strobes and requires an ATA controller that honors IORDY. Faster physical timing remains unqualified. See [the shared ATA contract](../../../shared/README.md).

This port targets the 25 MHz 386DX board with the TI TACT83000 chipset and Intel 82385 cache controller. The Mitsubishi OEM ROM supplies the memory-controller, cache and board-wiring reference. The working hardware has 2 MiB onboard and four 4 MiB banks on the expansion card.

The port boots on the physical board with expansion RAM, ROM shadowing and working 32 KiB cache. The user confirmed the reviewed POST and Setup image works. Software checks do not establish electrical stability or qualify faster RAM timings.

A reported configuration stops at POST code `11` with either a 3Com 3C509B or 3C509TP installed. The owner initially reported that the OEM BIOS completed POST, then direct testing reproduced the lockup with OEM as well. That corrects the earlier comparison. Another network card works with bAIos. Code `11` covers cold controller and DRAM initialization, before NIC ROM discovery.

The cold memory owner now disables both DMA controllers, inhibits parity/channel-check reporting, and tests and starts refresh before its first destructive RAM seed. This restores OEM prerequisites that bAIos previously applied too late. Complete hardware-operation comparisons and reset-to-boot checks cover the restored ordering and bounded timer failures.

The cause of the 3Com stop remains unconfirmed. [MP386-004](../roadmap.md) tracks this compatibility issue.

The [v0.2.0 release](../releases/v0.2.0.md) provides combined and split programmer images. It includes the legacy IDE and DOS A20 fixes and retains the existing firmware identity.

## Build and program

From the repository root, run:

    python -B mp386/tools/build.py

The build writes these files under `mp386/build/`:

| File | Bytes | Purpose |
| --- | --- | --- |
| `baios-mp386.bin` | 65536 | Complete system ROM |
| `baios-mp386-even.bin` | 32768 | Low/even byte EPROM |
| `baios-mp386-odd.bin` | 32768 | High/odd byte EPROM |

Use the even/odd assignments established by the original `mp386even.bin` and `mp386odd.bin` inputs. The build checks the reset entry, system checksum, sizes and complete lane recombination. `rom-checksums.json` includes the additive byte sum, `SUM32`, for each file.

The system ROM uses the VGA ROM on the installed video card. It does not contain a VGA ROM. Boot order defaults to CD-ROM, floppy, hard disk, then Disabled. Existing saved boot choices are retained. The shared disk services support the primary IDE master and slave.

Auto-detected CHS disks receive device-parameter initialization before the first read and after a channel reset. LBA disks retain their existing path. For a single WD Caviar WDAC2420, use the drive's Single configuration, with no jumper on J8.

The boot handoff clears the motherboard A20 override and leaves the keyboard-controller gate available to DOS. HIMEM.SYS can then enable and disable A20. Run hardware benchmarks without EMM386 if they use operations that its virtual machine does not support. The reported Landmark DMA-mode error under EMM386 remains an unconfirmed compatibility issue.

## Shared UI composition

This port uses the same [shared Setup bodies](../../../docs/development/rom-modules.md) inline. It has no private POST transport, ZX0 loader or PnP adoption. The source extraction and common-body consolidation preserve the complete 0.7.1 combined image and both programmer lanes. Its normal report contains 8,936 free system bytes and zero module RAM charge. The normal builder writes the exact final identity to `rom-footprint.json`.


## POST and configuration

Complete verified Save migrates legacy extensions to the [shared NV6 format](../../../docs/development/firmware.md). Logical 40h..7Fh still maps only to NVRAM 0200h..023Fh. Logical 33h..35h and 11h/13h/2Dh use the ordinary RTC. Recovery 69h maps to 0229h and remains outside the payload checksum. OEM records 0240h..02FFh remain unchanged. The new format preserves all 24 chipset bytes and the complete two-position IDE geometry.

Power-cycle the board after programming. If POST reports invalid configuration, press Enter to save defaults or Delete to open Setup. Saving defaults causes one restart. F10 saves Setup changes and restarts. No external OEM Setup disk is needed.

The port uses ordinary RTC bytes through index 3Fh. It stores the remaining bAIos configuration in Mitsubishi NVRAM 0200h..023Fh through the OEM port-48 protocol. This replaces part of the old OEM configuration. It does not restore or maintain the OEM format.

The board adapter initializes DRAM and keeps external cache off before using RAM. It qualifies the contiguous memory range, prepares the system-ROM shadow, and enters the shared bAIos POST flow. POST qualifies cache before the visible RAM test. The shared RAM sweep runs with either cache-switch setting and supports the normal Pause, Escape and Delete controls. Shadow and cache activation remain after RAM testing and the final Setup entry gate.

The Intel cache transition remains in the hardware adapter. Its temporary mappings and register order differ from the direct SRAM aperture used by other ports. POST and the summary show `32 KB` when the requested cache passes qualification, `Disabled` when the switch is off, and `Cache test failed` after a restored data-test failure. A controller failure that leaves the hardware state unverified still stops POST.

The Cyrix probe requires the CPU signature test and DIR0 value 07h. The late DRx2 path follows the supplied CX486 and FASTIO utilities after external cache activation. It checks CR0 and the programmed registers. A failed readback restores cache holdoff. POST reports the selected L1 policy before activation.

The VGA copy uses the OEM E000 staging sequence at 6FBE through 70AF. The generated map assigns MCU0 pages 2C and 2D after the system shadow backing. The firmware compares each copy, moves its map to C000 and enables read decode. It changes and restores a word through the conventional RAM aperture for each page to confirm the alias. POST verifies that the conventional RAM aperture is restored. If the copy or alias check fails, POST verifies both decoders and the cleared page maps before continuing. A failed cleanup stops POST. Warm startup clears the VGA maps before video initialization.

Build the optional DOS check with `nasm -f bin mp386/diagnostics/vgachk.asm -o mp386/build/diagnostics/VGACHK.COM` after creating the output directory. Run it in plain DOS after saving VGA shadow enabled. V0 confirms the saved choice, live policy and POST proof. VGACHK also recognizes the standalone flag from 0.12.0. VS means the saved bit is clear, VL means the live bit is clear and VM means POST did not confirm the map. VR indicates recovery, VI indicates invalid settings and V? indicates an unrecognized workspace.

CMOS checksum warnings do not qualify cache. The physical switch, SRAM test and current qualified memory range determine cache activation. Configuration warnings remain separate.

Onboard peripheral routing remains controlled by the board switches. Devices displays the supplied SW1/SW3 switch guide. Turn power off before changing a switch. The page does not claim a live SW1 readback because that input mapping is incomplete.

PnP descriptions freeze the actual port 5Fh input after POST. The parallel selector mapping 0/1/2/3 to 3BCh/378h/278h/disabled is source-inferred. The supplied switch chart names LPT1/2/3, the original OEM printer table at 8FB5 lists 3BCh/378h/278h in that order, and 0EA7..0ED4 translates the raw selector to EC values 00h/08h/04h/0Ch. Neither the chart nor the executed printer probe directly proves the selector-to-address wiring. Keep this qualification with the port evidence. The interface does not add software routing or probe attached devices. Changed fixed-resource requests fail without storage writes. An unchanged static request can migrate the complete saved record.

Fast Boot is on the Boot page. Disabled is the default and runs the full RAM sweep. Enabled limits that sweep to memory below 1 MiB. It does not reduce detected capacity. F9 restores all Setup defaults. Save applies changes after restart.

If power loss or a hard reset interrupts a timing trial, the next start uses working timing defaults so Delete can reach Setup. This does not report a RAM failure or consume a RAM retry. The saved timing data remain stored. Discard and canceled or failed Save keep safe timing selection; a fully verified Save releases it. Ctrl+Alt+Del retires an ordinary trial and retries the saved choices. Only an actual failed RAM comparison uses the RAM failure and retry path.

Chipset groups follow this order: Bus and DMA, Memory and ROM, Onboard Banks 1-2, then Expansion Banks 1-4. They expose bus clock selection and division, bus waits, DMA timing, refresh and memory-cycle timing, system-ROM shadowing, and separate timings for each RAM bank. Default values retain the working board timings. Page Mode and RAM Interleave remain automatic. The [timing contract](../research/timing-controls.md) records the decoded fields and preserved bits.

SW3/1 controls external cache. The original 386DX has no internal cache. Intel documents 32 KiB for the 82385, and the physical CACHECHK result agrees.

## Accepted memory behavior

With 18 MiB installed, the current qualified contiguous range ends at physical address `FE0000`. This gives 15,232 KiB of extended memory. The OEM reports the same 15,872 KiB total when it includes its 640 KiB base count. bAIos reserves 8 KiB for its workspace, so INT12 reports 632 KiB of base memory.

Both BIOSes expose sampled copies of the system ROM at `FF0000` and `FF8000`. Separate aperture tests show accessible backing RAM and RAM above 16 MiB. These results do not prove that the overlay is permanent or that RAM is defective. The user accepts the OEM-compatible contiguous limit until the chipset user's guide becomes available. The extra 2 MiB recovery and split-range E820 experiment are removed.

The OEM CACHECHK run repeatedly checks below 1 MiB instead of progressing. The working bAIos benchmark behavior is accepted. Attempts to change this mapping are deferred. [MP386-002](../roadmap.md) records this decision.

## Software checks and evidence

Run each focused check from the repository root:

    python -B mp386/tools/test-port.py --case image
    python -B mp386/tools/test-post.py
    python -B mp386/tools/test-cache.py --image mp386/build/baios-mp386.bin --case instructions
    python -B mp386/tools/test-port.py --case boot
    python -B mp386/tools/test-port.py --case setup
    python -B mp386/tools/test-port.py --case ram
    python -B mp386/tools/test-setup-controls.py --image mp386/build/baios-mp386.bin --boot
    python -B mp386/tools/test-ata-chs.py --image mp386/build/baios-mp386.bin
    python -B mp386/tools/test-a20-handoff.py --image mp386/build/baios-mp386.bin
    python -B mp386/tools/test-boot-source.py --image mp386/build/baios-mp386.bin
    python -B mp386/tools/test-rom-window.py --image mp386/build/baios-mp386.bin

The checks require NASM, Python, Unicorn and Capstone from the existing project toolchain. Reference comparisons use the supplied OEM even/odd ROMs. Building this port itself requires no vendor ROM file. The cache, memory and shadow test commands also provide individual reference-comparison cases through their `--case` options.

Three historical checks remain outside current validation: two retired bench probes and the `test-port.py --case retained` comparison pinned to the old `a8d0542` whole-ROM result. The latter reverses only the former Auto CHS patch and does not permit the later shared-code changes. Its original source and hashes remain unchanged. `tools/update-ports.py --historical` attempts these checks under their original conditions; failures remain failures. Current image integrity, retained hardware windows and input preservation still apply.

The device fixtures execute the assembled firmware from its reset vector. They model external AT devices, VGA services, TI register access, DRAM probe aliases, and a conservative 64-byte RTC with separate Mitsubishi NVRAM. The independent signed boot sector uses the installed disk and extended-memory services. These synthetic results establish source integration and reference agreement. They do not establish electrical behavior, real VGA compatibility, RAM stability or cache operation on the board.

Startup progress codes precede and follow the reference routines. `10` means startup entered, `11` enters cold TI initialization, `12` returns from it, `20` starts the early keyboard-controller transaction, `21` completes it, `22` enters the normal memory-map continuation, and `23` reaches RAM workspace setup. An unusable cold memory result halts within `11`. `E2` stops on an early keyboard-controller failure. No progress output occurs inside the TI routines.

The [reference assessment](../research/initial-reference-assessment.md) describes the supplied images and missing register guide. The [port roadmap](../roadmap.md) tracks the port and accepted limits.

Preview build cleanup with:

    powershell -NoProfile -File tools/clean-build.ps1 -Port mp386 -WhatIf

The port retains current images, the active worktree, original diagnostics, research inputs and current comparison results.
