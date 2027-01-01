; MP386 plain DOS. One status code, no configuration writes.
bits 16
org 100h
    mov dl,'?'
    xor ax,ax
    mov es,ax
    mov ax,[es:40Eh]
    cmp ax,9E00h
    jne report
    mov es,ax
    cmp dword [es:1004h],5833504Dh
    jne report
    pushf
    cli
    mov bl,29h
    call read_nv
    cmp al,0D2h
    je recovery
    mov bl,17h
    call read_nv
    test al,2
    jnz saved
    mov bl,2Bh
    call read_nv
    and al,1
    shl al,1
saved:
    popf
    mov dl,'I'
    cmp byte [es:174h],1
    jne report
    mov dl,'S'
    test al,2
    jz report
    mov dl,'L'
    test byte [es:61h],2
    jz report
    mov dl,'M'
    cmp byte [es:1003h],1
    jne report
    mov dl,'0'
    jmp report
recovery:
    popf
    mov dl,'R'
report:
    mov [result],dl
    mov dx,line
    mov ah,9
    int 21h
    mov ax,4C00h
    int 21h
read_nv:
    in al,48h
    out 48h,al
    mov al,2
    out 48h,al
    mov al,bl
    out 48h,al
    in al,48h
    out 48h,al
    ret
line db 'V'
result db '?',13,10,'$'
