/* mem.exe: herramienta de búsqueda para speed.exe (solo para investigar).
   mem dump ARCHIVO         -> copia la memoria escribible del juego: por región [base u32][tam u32][bytes]
   mem leerf DIR [n]        -> n floats desde DIR (hex)
   mem ponerf DIR v1 [v2..] -> escribe floats desde DIR (hex) */
#include <windows.h>
#include <tlhelp32.h>
#include <stdio.h>
#include <stdlib.h>
static HANDLE abrir(void){HANDLE s=CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS,0);PROCESSENTRY32 e={sizeof e};DWORD pid=0;
 for(BOOL ok=Process32First(s,&e);ok;ok=Process32Next(s,&e))if(!_stricmp(e.szExeFile,"speed.exe")){pid=e.th32ProcessID;break;}
 CloseHandle(s);return pid?OpenProcess(PROCESS_VM_READ|PROCESS_VM_WRITE|PROCESS_VM_OPERATION|PROCESS_QUERY_INFORMATION,0,pid):0;}
int main(int c,char**v){HANDLE h=abrir();if(!h){puts("speed.exe no está abierto");return 1;}
 if(c>2&&!strcmp(v[1],"dump")){FILE*f=fopen(v[2],"wb");MEMORY_BASIC_INFORMATION m;unsigned long long tot=0;char*buf=malloc(1<<24);
  for(DWORD a=0x10000;a<0x7fff0000&&VirtualQueryEx(h,(LPCVOID)a,&m,sizeof m);a=(DWORD)m.BaseAddress+m.RegionSize){
   if(m.State!=MEM_COMMIT||!(m.Protect&(PAGE_READWRITE|PAGE_EXECUTE_READWRITE))||(m.Protect&PAGE_GUARD))continue;
   for(DWORD o=0;o<m.RegionSize;o+=1<<24){DWORD n=m.RegionSize-o;if(n>(1<<24))n=1<<24;SIZE_T r=0;DWORD b=(DWORD)m.BaseAddress+o;
    if(!ReadProcessMemory(h,(LPCVOID)b,buf,n,&r)||!r)continue;DWORD rr=r;fwrite(&b,4,1,f);fwrite(&rr,4,1,f);fwrite(buf,1,r,f);tot+=r;}}
  fclose(f);printf("copiados %llu MB\n",tot>>20);return 0;}
 if(c>2&&!strcmp(v[1],"leerf")){DWORD a=strtoul(v[2],0,16);int n=c>3?atoi(v[3]):3;for(int i=0;i<n;i++){float x;ReadProcessMemory(h,(LPCVOID)(a+4*i),&x,4,0);printf("%08lx %g\n",a+4*i,x);}return 0;}
 if(c>3&&!strcmp(v[1],"ponerf")){DWORD a=strtoul(v[2],0,16);for(int i=3;i<c;i++){float x=atof(v[i]);WriteProcessMemory(h,(LPVOID)(a+4*(i-3)),&x,4,0);}puts("ok");return 0;}
 if(c>4&&!strcmp(v[1],"bucle")){DWORD a=strtoul(v[2],0,16);int ms=atoi(v[3]);float x[8];int n=c-4;if(n>8)n=8;for(int i=0;i<n;i++)x[i]=atof(v[4+i]);
  DWORD t0=GetTickCount();while(GetTickCount()-t0<(DWORD)ms){WriteProcessMemory(h,(LPVOID)a,x,4*n,0);Sleep(1);}puts("ok");return 0;}
 puts("uso: bucle DIR ms v.. | dump F | leerf DIR [n] | ponerf DIR v..");return 2;}
