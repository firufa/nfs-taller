/* Solo lee: coche en uso y coches del refugio de NFS MW 1.3. Base = [[0x91CF90]+0x10]; en uso = handle en +0xA8;
   tabla de coches en +0x414 (200 x 0x14: handle, FEKey, VehicleKey, FilterBits...). Salida: "enuso <FEKey> <VehicleKey>", "rapida <FEKey> <VehicleKey>" (coche a la vista en Carrera rápida,
   handle en [0x91CF90]+0x44, visto el 22-dic-2026 en Circuito) y "refugio <FEKey>". */
#include <windows.h>
#include <tlhelp32.h>
#include <stdio.h>
int main(void){
  HANDLE s=CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS,0); PROCESSENTRY32 e={sizeof e}; DWORD pid=0;
  for(BOOL ok=Process32First(s,&e);ok;ok=Process32Next(s,&e)) if(!_stricmp(e.szExeFile,"speed.exe")){pid=e.th32ProcessID;break;}
  if(!pid){puts("cerrado");return 1;}
  HANDLE h=OpenProcess(PROCESS_VM_READ,FALSE,pid); DWORD p=0,b=0,uso=0,rap=0,rec[5];
  ReadProcessMemory(h,(LPCVOID)0x91CF90,&p,4,0); if(p) ReadProcessMemory(h,(LPCVOID)(p+0x10),&b,4,0);
  if(!b){puts("sinpartida");return 3;}
  ReadProcessMemory(h,(LPCVOID)(b+0xA8),&uso,4,0); ReadProcessMemory(h,(LPCVOID)(p+0x44),&rap,4,0);
  for(int k=0;k<200;k++){ if(!ReadProcessMemory(h,(LPCVOID)(b+0x414+k*0x14),rec,0x14,0)) break;
    if(rec[0]==0xFFFFFFFF) continue;
    if(rec[0]==uso) printf("enuso %08lx %08lx\n",rec[1],rec[2]);
    if(rec[0]==rap) printf("rapida %08lx %08lx\n",rec[1],rec[2]);
    DWORD f=rec[3]; if((f&0xF0000)&&((f>>1)&1)&&!(f&0x40)) printf("refugio %08lx\n",rec[1]); }
  return 0;}
