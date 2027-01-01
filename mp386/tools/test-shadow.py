"""OEM allocation, native shadow I/O and fault-path checks; no hardware claims."""
import argparse
import importlib
import json
import struct
from pathlib import Path

from unicorn import UC_HOOK_CODE
from unicorn import x86_const as x

from fixture import Tiger, PORT

memory = importlib.import_module('test-memory')
port = importlib.import_module('test-port')
PAIRS = ((16, 16), (64, 64), (64, 64))


def configured(image, pairs=PAIRS, cache=False):
    m = Tiger(image, controllers=pairs, cache=cache)
    memory.window(m, m.symbol('startup'), m.symbol('.ram_ready', 'startup'))
    counts = [p for pair in pairs for p in pair]+[0]*(6-len(pairs)*2)
    m.cpu.mem_write(0x9F010, struct.pack('<6HH', *counts, len(pairs)))
    assert m.controls[0xE0] == 0 and not m.controls[0xE2] & 2
    m.cpu.mem_write(0x9F01F, b'\x01')
    m.cpu.mem_write(0x9E061, b'\x01')  # System ROM Shadow defaults to Enabled.
    return m


def invoke(m, name, **kwargs):
    stop = m.symbol('core_verify_initialization')
    m.cpu.mem_write(0x6FFE, struct.pack('<H', stop))
    registers = ((x.UC_X86_REG_SS, 0), (x.UC_X86_REG_SP, 0x6FFE),
                 (x.UC_X86_REG_FS, 0x9E00), (x.UC_X86_REG_EFLAGS, 0x646))
    memory.window(m, m.symbol(name), stop, registers, **kwargs)
    assert m.cpu.reg_read(x.UC_X86_REG_SP) == 0x7000
    assert m.cpu.reg_read(x.UC_X86_REG_EFLAGS) == 0x646


def backing(m):
    return bytes(m.ram_banks[0, 0][0xA0000:0xB0000])


def records(image):
    results = []
    for pairs in (PAIRS, ((16, 0), (64, 64), (0, 0)), ((16, 0), (0, 0), (64, 64))):
        m = configured(image, pairs)
        data = bytes(m.cpu.mem_read(0x600, 256))
        high = next(unit for unit, pair in enumerate(pairs) if sum(sum(p) for p in pairs[:unit+1]) > 16)
        local = 16-sum(sum(p) for p in pairs[:high])
        assert struct.unpack_from('<H', data, 0xAD)[0] == high*0x1000+local*4
        assert data[0x4E:0x50] == bytes((40, 4)) and data[0x81] == 1
        assert struct.unpack_from('<H', data, 0xB3)[0] == 0x28
        assert all(m.maps[0, False, 0x3C+i] == 0x8028+i for i in range(4))
        for address in (0x100000, 0x1FFFFF):
            assert m.ram_key(address) is not None
        results.append(memory.mapper_comparison(image, pairs))
    return results


def prepare(image):
    m = configured(image)
    preserved = bytes((i*37+11)&255 for i in range(16384))
    m.write_bus(0x80000, preserved)
    original_maps = dict(m.maps)
    fill_io = []
    begin, end = (m.symbol(name, 'mp_shadow_prepare') for name in ('.fill_begin', '.fill_end'))
    def capture(cpu, address, size, unused):
        if address == 0xF0000+begin:
            m.ti_trace['cold'].clear()
        if address == 0xF0000+end:
            fill_io.extend(memory.hardware_trace(m))
    hook = m.cpu.hook_add(UC_HOOK_CODE, capture)
    invoke(m, 'mp_shadow_prepare')
    m.cpu.hook_del(hook)
    assert m.maps == original_maps, 'Aperture mapping was not restored'
    assert m.ram_banks[0, 0][0x80000:0x84000] == preserved
    assert backing(m) == Path(image).read_bytes(), 'Not every ROM byte reached backing'
    assert m.shadow_written == set(range(0xF0000, 0x100000))
    assert m.cpu.mem_read(0x9F01E, 1) == b'\x01'
    assert all(m.ti[unit*256+7] == 0 for unit in range(3))
    # Keep the existing safe boundary when a high window is not writable RAM.
    original_decoder = m.ram_key
    m.ram_key = lambda address: None if 0xFE0000 <= address < 0x1000000 else original_decoder(address)
    m.cpu.reg_write(x.UC_X86_REG_EAX, 18*1024*1024)
    invoke(m, 'memory_qualify_contiguous')
    assert m.cpu.reg_read(x.UC_X86_REG_EAX) == 0xFE0000
    m.ram_key = original_decoder
    # Run the unmodified native fill with only its private record read replaced.
    native = configured(image)
    data = bytes(native.cpu.mem_read(0x600, 256))
    native.ti_trace['cold'].clear()
    memory.window(native, 0x6F59, 0x6FA6,
                  ((x.UC_X86_REG_SS, 0), (x.UC_X86_REG_SP, 0x7000)),
                  raw=memory.oem_image(), record_reads=data)
    assert fill_io == memory.hardware_trace(native), 'Native fill hardware operation order'
    assert backing(native) == memory.oem_image()
    # The native late owner reads MCU0 and writes the modified word first to
    # the source controller, then to every controller. This is persistent state.
    native.ti_trace['cold'].clear()
    memory.window(native, 0x89E7, 0x8A73, record_reads=data)
    m.ti_trace['cold'].clear()
    invoke(m, 'mp_shadow_activate')
    assert memory.hardware_trace(m) == memory.hardware_trace(native)
    assert all(m.ti[unit*256+7] == 0xAA00 for unit in range(3))
    assert bytes(m.cpu.mem_read(0xF0000, 65536)) == Path(image).read_bytes()
    assert m.cpu.mem_read(0x9F01E, 1) == b'\x02'
    return dict(full_copy_bytes=len(m.shadow_written), native_fill_io=len(fill_io),
                native_activation_io=len(memory.hardware_trace(m)), aperture_restored=True,
                unwritable_boundary_still_limited_KiB=16256)


def vga(image):
    m = configured(image)
    m.cpu.mem_write(0x9F01E, b'\x01')
    original = dict(m.maps)
    invoke(m, 'mp_vga_shadow')
    assert m.maps == original and m.ti[6] == 0
    m.cpu.mem_write(0x9E061, b'\x03')
    m.cpu.mem_write(0xC0002, b'\x80')
    invoke(m, 'mp_vga_shadow')
    assert m.maps == original and m.ti[6] == 0
    for pages in (1, 2):
        size = pages*16384
        rom = bytearray(range(256))*(size//256)
        rom[:3] = bytes([0x55, 0xAA, size//512])
        rom[-1] = (rom[-1]-sum(rom)) & 255
        m.cpu.mem_write(0xC0000, bytes(rom))
        invoke(m, 'mp_vga_shadow')
        assert m.cpu.mem_read(0x9F003, 1) == b'\x01'
        assert m.ram_banks[0, 0][0xB0000:0xB0000+size] == rom
        assert all(m.ti[i*256+6] == (2 if pages == 1 else 10) and m.ti[i*256+7] == 0 for i in range(3))
        assert all(m.shadow_route(0xC0000+i*16384) == ((0,0,0xB0000+i*16384),2) for i in range(pages))
        assert m.ram_key(0xC0000+size) is None and m.ram_key(0xE0000) is None
        m.cpu.mem_write(0x50C, b'\x03\x00')
        m.cpu.reg_write(x.UC_X86_REG_DS,0)
        invoke(m, 'mp_memory_shadow_cleanup')
        assert m.maps == original and all(m.ti[i*256+6] == 0 for i in range(3))
    # Readback of MCU6 alone does not prove the CPU sees the copied RAM.
    route = m.shadow_route
    m.shadow_route = lambda addr: (None,0) if 0xC4000 <= addr < 0xC8000 else route(addr)
    m.raw_mem_write(0xC0000,bytes(rom))
    invoke(m, 'mp_vga_shadow')
    assert m.maps == original and m.cpu.mem_read(0x9F003,1) == b'\x00'
    assert m.ram_banks[0,0][0xB0000:0xB8000] == rom
    m.shadow_route = route
    class BadRAM(bytearray):
        def __setitem__(self, index, value):
            super().__setitem__(index, value ^ (index == 0xB7123))
    m.ram_banks[0, 0] = BadRAM(m.ram_banks[0, 0])
    invoke(m, 'mp_vga_shadow')
    assert m.maps == original and m.cpu.mem_read(0x9F003,1) == b'\x00'
    assert all(m.ti[i*256+6] == m.ti[i*256+7] == 0 for i in range(3))
    # Reject cleanup writes after a real mapping change, including the
    # successful proof and a failed second-page alias check.
    class Stuck(dict):
        def __setitem__(self, key, value):
            if key != target or value != restored:
                super().__setitem__(key, value)

    for target, restored, reject_alias in (
            ((0, False, 0x20), 0x8020, False), ((0, False, 0x20), 0x8020, True),
            (0x106, 0, True), (0x107, 0, False),
            ((0, False, 0x30), 0, True), ((0, False, 0x38), 0, False)):
        m = configured(image)
        m.cpu.mem_write(0x9F01E, b'\x01')
        m.cpu.mem_write(0x9E061, b'\x03')
        m.cpu.mem_write(0xC0000, bytes(rom))
        route = m.shadow_route
        if reject_alias:
            m.shadow_route = lambda addr: (None,0) if 0xC4000 <= addr < 0xC8000 else route(addr)
        m.maps, m.ti = Stuck(m.maps), Stuck(m.ti)
        memory.window(m, m.symbol('mp_vga_shadow'), m.symbol('mp_memory_failed'),
                      ((x.UC_X86_REG_SS, 0), (x.UC_X86_REG_SP, 0x6FFE),
                       (x.UC_X86_REG_FS, 0x9E00)))
        assert m.cpu.mem_read(0x9F003, 1) == b'\x00'
        assert (m.ti if isinstance(target, int) else m.maps)[target] != restored
    return dict(vga_kib=[16,32], rollback=True, warm_cleanup=True, rejected_cleanup=6)


def upgrade_boot(image):
    """Exercise the real Setup save, reset and POST with a synthetic DRx2."""
    setup = importlib.import_module('test-setup-controls')
    seed = setup.cache.configured(image)
    seed.cpu.mem_write(0x40E, struct.pack('<H', 0x9E00))
    seed.cpu.mem_write(0x413, struct.pack('<H', 632))
    setup.invoke(seed, 'setup_defaults')
    setup.invoke(seed, 'settings_save')
    setup.saved_chipset_patch(image, seed, {0: 1})
    down, right, enter = [0xE0, 0x50], [0xE0, 0x4D], [28]
    menu = down*4+enter+down+enter+down*4
    edit_cpu = down+right+down+right
    cases = []
    class StuckC6(dict):
        def __setitem__(self, index, value):
            if index != 0xC6 or value:
                super().__setitem__(index, value)

    def boot(name, old, device, shadows, options, keys=None):
        m = port.machine(image, cache=True, drx2=device is not None)
        if device is not None:
            m.cyrix = (StuckC6 if name == 'fault' else dict)({0xFE: device})
        m.cmos[:], m.nvram[:] = old.cmos, old.nvram
        m.script_after_post = []
        opened, choices, before = [], [], []
        supported = device == 7
        label = ('Disabled' if options & 1 else 'Enabled') if supported else (
            'Not present' if device is None else 'Disabled')
        early = 0xF0000+m.symbol('post_early_setup')
        prompt = 0xF0000+m.symbol('.input','setup_main')
        finish = 0xF0000+m.symbol('option_rom_discovery')
        def observe(mm, address):
            if address == early:
                if keys and not opened:
                    opened.append(True)
                    mm.pending.extend((0xE0,0x53))
                    mm.script = keys+[0x44,28]
                    mm.post_script_armed = True
                elif not keys or mm.reset_count:
                    before.append(mm.text(3,24,12).strip())
            if address == prompt and mm.cpu.mem_read(mm.base+0x278,1)[0] == 2:
                choices.append(tuple(mm.text(i,48,12).strip() for i in (11,12)))
            if address != finish:
                return
            assert mm.reset_count == int(bool(keys))
            assert mm.nvram[0x217] == shadows and mm.nvram[0x22A] == options
            assert ('Cx486DRx2' in mm.text(2,24,35)) == supported, mm.text(2,0,70)
            assert before and before[0] == label, (name,before,label)
            assert mm.text(3,24,12).strip() == label, mm.text(3,0,70)
            if supported:
                off = options & 1 or name == 'fault'
                assert mm.cyrix[0xC0] == (0 if off else 19)
                assert mm.cyrix[0xC3] == (8 if options & 2 else 0)
                assert mm.cyrix[0xC6] == (15 if off else 0)
                assert mm.cpu.reg_read(x.UC_X86_REG_CR0) & 0x60000000 == (0x40000000 if off else 0)
            elif device is None:
                assert not getattr(mm,'cpu_probe_io',[])
            else:
                assert 0xC3 not in mm.cyrix and mm.cyrix[0xC6] == 15
            assert mm.ti[6] == (10 if shadows & 2 else 0)
            assert mm.ti[7] == (0xAA00 if shadows & 1 else 0)
            for row, bit in ((16,2),(17,1)):
                assert mm.text(row,24,24).startswith('Shadowed' if shadows & bit else 'Not shadowed')
            cases.append(name)
        m.code_observer = observe
        m.boot(count=5000000)
        assert m.booted and cases[-1] == name
        if keys:
            assert choices[0] == ('Enabled','Disabled'), choices
            if supported:
                assert choices[-1] == ('Disabled','Enabled'), choices
            else:
                assert set(choices) == {choices[0]}
        print('PASS', name, flush=True)
        return m

    for name,device in [('default',7),('fault',7),('other',5),('386',None)]:
        boot(name,seed,device,1,0,None if device == 7 else menu+down+edit_cpu)
    for shadows in (3,2):
        keys = menu+([] if shadows == 3 else right)+down+right+edit_cpu
        saved = boot('save'+str(shadows),seed,7,shadows,3,keys)
        boot('cold'+str(shadows),saved,7,shadows,3)
    return cases


def failures(image):
    results = []
    for fault in ('no-holdoff', 'wrong-F-map', 'competing-aperture', 'pattern', 'copy'):
        m = configured(image)
        if fault == 'no-holdoff':
            m.cpu.mem_write(0x9F01F, b'\x00')
        if fault == 'wrong-F-map':
            m.maps[0, False, 0x3C] = 0x8001
        if fault == 'competing-aperture':
            m.maps[1, False, 0x20] = 0x8000
        if fault in ('pattern', 'copy'):
            class BadRAM(bytearray):
                def __setitem__(self, index, value):
                    if index == 0xA0123 and (fault == 'pattern' or m.ti[7] == 0x5500):
                        value ^= 1
                    super().__setitem__(index, value)
            m.ram_banks[0, 0] = BadRAM(m.ram_banks[0, 0])
        old_maps = dict(m.maps)
        invoke(m, 'mp_shadow_prepare')
        assert m.maps == old_maps
        assert m.cpu.mem_read(0x9F01E, 1) == b'\x00'
        assert len(m.shadow_written) == (65536 if fault == 'copy' else 0)
        invoke(m, 'mp_shadow_activate')
        assert all(m.ti[unit*256+7] == 0 for unit in range(3))
        results.append(dict(fault=fault, shadow_disabled=True, aperture_restored=True))
    return results


def boots(image):
    results = []
    seed = port.machine(image, cache=True)
    seed.boot()
    for pairs in (((16, 16),), PAIRS):
        m = port.machine(image, controllers=pairs, cache=False)
        m.cmos[:] = seed.cmos
        m.nvram[:] = seed.nvram
        m.script_after_post = []
        rendered = []
        warm = False
        preserved = []
        def post_status(mm, address):
            if (warm or pairs == PAIRS) and address == 0xF0000+mm.symbol('chipset_visible_ram_test'):
                # Exercise the real Escape path; the unchanged18MiB RAM sweep
                # is outside this focused shadow integration check.
                mm.pending.append(0x01)
            if warm and address == 0xF0000+mm.symbol('post_ui_begin'):
                assert mm.ram_banks[0, 1][0x80000:0x80004] == b'KEEP'
                preserved.append(True)
            if address == 0xF0000+mm.symbol('option_rom_discovery'):
                assert 'Not shadowed' in mm.text(16, 24, 40)
                assert 'Shadowed' in mm.text(17, 24, 40)
                rendered.append(True)
        m.code_observer = post_status
        m.boot(count=100000000)
        assert m.booted and not m.reset_count
        assert m.cpu.mem_read(m.base+0x101E, 1) == b'\x02'
        assert backing(m) == Path(image).read_bytes()
        assert rendered
        print('PASS cold shadow boot', pairs, flush=True)
        m.controls[0xE1] |= 0x20
        m.write_bus(0x180000, b'KEEP')
        copies = m.shadow_writes
        cold = len(m.ti_trace['cold'])
        warm = True
        m.boot(warm=True)
        assert m.booted and m.shadow_writes >= copies+65536
        assert len(m.ti_trace['cold']) == cold
        assert len(rendered) == 2
        assert preserved
        assert all(m.ti[unit*256+7] == 0xAA00 for unit in range(len(pairs)))
        results.append(dict(controllers=pairs, cold=True, warm=True, extended_payload_preserved_through_shadow_prepare=True))
        print('PASS cold/warm shadow boot', pairs, flush=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, default=PORT/'build/oem-shadow/baios-mp386.bin')
    parser.add_argument('--case', choices=('upgrade', 'vga', 'records', 'prepare', 'failures', 'boot'), required=True)
    args = parser.parse_args()
    result = {'upgrade': upgrade_boot, 'vga': vga, 'records': records, 'prepare': prepare, 'failures': failures, 'boot': boots}[args.case](args.image)
    (args.image.parent/f'shadow-{args.case}.json').write_text(json.dumps(result, indent=2)+'\n')
    print('PASS', args.case, json.dumps(result))


if __name__ == '__main__':
    main()
