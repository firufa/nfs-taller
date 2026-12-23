/* Dinero ilimitado para NFS Most Wanted 2005 (speed.exe 1.3, Wine).
   Dinero de la carrera = [[0x91CF90] + 0x10] + 0xB4  (sacado de NFSMWExtraOptions: CareerSettings+0xA8, campo +0xC).
   Uso: dinero desbloquear [1|0] | dinero leer | dinero poner N | dinero vigilar [N]  (vigilar: rellena a N cada 2 s mientras el juego esté abierto) */
#include <windows.h>
#include <tlhelp32.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static HANDLE abrir(void) {
    HANDLE s = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    PROCESSENTRY32 e = { sizeof e };
    DWORD pid = 0;
    for (BOOL ok = Process32First(s, &e); ok; ok = Process32Next(s, &e))
        if (!_stricmp(e.szExeFile, "speed.exe")) { pid = e.th32ProcessID; break; }
    CloseHandle(s);
    return pid ? OpenProcess(PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION | SYNCHRONIZE, FALSE, pid) : NULL;
}

/* Devuelve la dirección del dinero o 0 si aún no hay partida cargada. */
static DWORD direccion(HANDLE h) {
    DWORD a = 0, b = 0;
    if (!ReadProcessMemory(h, (LPCVOID)0x91CF90, &a, 4, NULL) || !a) return 0;
    if (!ReadProcessMemory(h, (LPCVOID)(a + 0x10), &b, 4, NULL) || !b) return 0;
    return b + 0xA8 + 0xC;
}

int main(int argc, char **argv) {
    const char *ord = argc > 1 ? argv[1] : "leer";
    if (!strcmp(ord, "desbloquear")) {  /* interruptor UnlockAllThings del juego (el mismo que cambia F5 de Extra Options) */
        HANDLE g = abrir();
        if (!g) { puts("speed.exe no está abierto"); return 1; }
        BYTE b = (BYTE)(argc > 2 ? atoi(argv[2]) != 0 : 1), r = 9;
        if (!WriteProcessMemory(g, (LPVOID)0x926124, &b, 1, NULL)) { puts("no pude escribir"); return 4; }
        ReadProcessMemory(g, (LPCVOID)0x926124, &r, 1, NULL);
        printf("desbloqueo de todo: %s\n", r ? "ENCENDIDO" : "apagado");
        return r == b ? 0 : 4;
    }
    long meta = argc > 2 ? atol(argv[2]) : 9999999;
    if (meta < 0 || meta > 99999999) { puts("cantidad fuera de rango (0..99999999)"); return 2; }
    HANDLE h = abrir();
    if (!h) { puts("speed.exe no está abierto"); return 1; }
    DWORD d = direccion(h);
    int v = 0;
    if (!d || !ReadProcessMemory(h, (LPCVOID)d, &v, 4, NULL)) { puts("no encuentro la partida (¿estás en el menú principal?)"); return 3; }
    printf("dinero actual: %d\n", v);
    if (!strcmp(ord, "leer")) return 0;
    int n = (int)meta;
    if (!strcmp(ord, "poner")) {
        if (!WriteProcessMemory(h, (LPVOID)d, &n, 4, NULL)) { puts("no pude escribir"); return 4; }
        ReadProcessMemory(h, (LPCVOID)d, &v, 4, NULL);
        printf("dinero ahora: %d\n", v);
        return v == n ? 0 : 4;
    }
    if (!strcmp(ord, "vigilar")) {
        puts("vigilando: se rellena mientras el juego siga abierto");
        fflush(stdout);
        /* límite: termina solo cuando se cierra el juego */
        BYTE uno = 1;
        while (WaitForSingleObject(h, 2000) == WAIT_TIMEOUT) {
            WriteProcessMemory(h, (LPVOID)0x926124, &uno, 1, NULL);  /* mantiene todo desbloqueado aunque se pulse F5 */
            d = direccion(h);
            if (d && ReadProcessMemory(h, (LPCVOID)d, &v, 4, NULL) && v < n - n / 10)
                WriteProcessMemory(h, (LPVOID)d, &n, 4, NULL);
        }
        puts("juego cerrado: fin");
        return 0;
    }
    puts("orden desconocida: leer | poner N | vigilar [N]");
    return 2;
}
