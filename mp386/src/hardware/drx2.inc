mp_drx2_detect:
    pushfd
    pushad
    cli
    mov byte [fs:HW_DRX2],0
    call cpu_query_identity
    jnc .done
    mp_cyrix_test
    jne .done
    ; FASTIO.EXE performs this same read. DIR0 07h is the retail DRx2.
    mov al,0xFE
    out 0x22,al
    in al,0x23
    cmp al,7
    jne .done
    mov byte [fs:HW_DRX2],1
.done:
    popad
    popfd
    ret

mp_drx2_enable:
    pushfd
    pushad
    cli
    cmp byte [fs:HW_DRX2],1
    jne .done
    mov dl,[fs:C_CHIP+MP_CPU_OPTIONS]
    ; CX486 Q: clear NW, flush, then bracket each indexed write with INVD.
    ; Also clear CD in case firmware inherited cache disable on warm reset.
    mov eax,cr0
    and eax,0x9FFFFFFF
    test dl,MP_L1_OFF
    jz .apply
    or eax,0x40000000
.apply:
    mov edi,eax
    mov cr0,eax
    wbinvd
    jmp short $+2
    mov bl,0xC0
.write:
    call .value
    invd
    jmp short $+2
    mov al,bl
    out 0x22,al
    mov al,bh
    out 0x23,al
    invd
    inc bl
    cmp bl,0xD0
    jb .write
    mov eax,cr0
    xor eax,edi
    test eax,0x60000000
    jnz .failed
    mov bl,0xC0
.verify:
    ; CC_2 is absent from the supplied configuration and may read reserved bits.
    cmp bl,0xC2
    je .next
    call .value
    mov al,bl
    out 0x22,al
    in al,0x23
    cmp al,bh
    jne .failed
.next:
    inc bl
    cmp bl,0xD0
    jb .verify
    ; Match CACHE.BAT: FASTIO follows the cache configuration.
    mov al,0xFE
    out 0x22,al
    in al,0x23
    cmp al,7
    jne .failed
    test dl,MP_L1_OFF
    jnz .done
    mov byte [fs:HW_DRX2],2
    jmp .done
.failed:
    mov al,0xC3
    out 0x22,al
    xor al,al
    out 0x23,al
    mov eax,cr0
    or eax,0x40000000
    mov cr0,eax
    invd
    mp_cpu_holdoff
.done:
    popad
    popfd
    ret

; CX486.CFG uses CCR0=13h. NO_CACHE uses NCR1 to exclude all memory.
; The supplied Windows notes identify CCR3 bit 3 as the pipeline switch.
.value:
    xor bh,bh
    cmp bl,0xC3
    jne .cache
    test dl,MP_PIPELINE
    jz .return
    mov bh,8
    ret
.cache:
    test dl,MP_L1_OFF
    jnz .off
    cmp bl,0xC0
    jne .return
    mov bh,0x13
    ret
.off:
    cmp bl,0xC6
    jne .return
    mov bh,0x0F
.return:
    ret
