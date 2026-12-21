// Shiny Pilot standalone mGBA frontend, x64 Windows. Single-threaded CPU + Lua.
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <windowsx.h>
#include <shellapi.h>
#include <mmsystem.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdbool.h>
#include <time.h>
#include <wchar.h>
#include "libretro.h"
#include "lua.h"
#include "lualib.h"
#include "lauxlib.h"
extern void pilot_clock(int64_t);
extern unsigned pilot_read(unsigned);
#include "roamer.h"

#define SAVE_SIZE 131072
static HWND win;
static wchar_t dir[2048],stem[256],battery[2600],ini[2200];
static HANDLE saveLock=INVALID_HANDLE_VALUE;
static char ipc[3072],luaPath[3100],code[5];
static unsigned char original[SAVE_SIZE];
static uint32_t pixels[240*160];
static BITMAPINFO bi;
static unsigned keys,joy,frames,fmt;
static int closing,paused,begin,stop,bridge,hidden,fast,draw,lag,passive,fastkey;
static int64_t minute;
static double freq,deadline,lastDraw;
static const char *names[]={"B","","select","start","up","down","left","right","A","","L","R"};
static int vk[]={ 'X',0,VK_BACK,VK_RETURN,VK_UP,VK_DOWN,VK_LEFT,VK_RIGHT,'Z',0,'A','S'};
static int rebind=-1;
static int sound=1,manualAudio;
static double seconds(void){ LARGE_INTEGER now;QueryPerformanceCounter(&now);return now.QuadPart/freq;}
static void title(void){
 wchar_t text[256];
 if(rebind>=0)swprintf(text,256,L"mGBA  |  %hs  -  请按新键，Esc 取消",names[rebind]);
 else swprintf(text,256,L"Shiny Pilot  ·  mGBA 0.10.5  |  %hs  |  %ls",code,paused?L"已暂停，按 P 继续":bridge&&!passive?L"自动操作中":L"游戏中");
 SetWindowTextW(win,text);
}
static int write_file(const wchar_t *path,const void *data,size_t n){
 wchar_t tmp[3000];swprintf(tmp,3000,L"%ls.tmp",path);
 FILE *fp=_wfopen(tmp,L"wb");if(!fp)return 0;
 int ok=fwrite(data,1,n,fp)==n;
 if(fclose(fp)||!ok)return 0;
 return MoveFileExW(tmp,path,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)!=0;
}
static unsigned char* flash(void){return retro_get_memory_size(0)==SAVE_SIZE?retro_get_memory_data(0):NULL;}
// Keep the lock separate from the .sav: write_file replaces that file on
// each commit. Both the DOS alias and long path resolve to the same lock.
static int claim_save(void){
 const char *probe=getenv("PILOT_MGBA_READ_ONLY");
 if(probe&&!strcmp(probe,"1"))return 1;
 wchar_t path[2620];swprintf(path,2620,L"%ls.lock",battery);
 saveLock=CreateFileW(path,GENERIC_READ|GENERIC_WRITE,0,NULL,OPEN_ALWAYS,
                      FILE_ATTRIBUTE_TEMPORARY|FILE_FLAG_DELETE_ON_CLOSE,NULL);
 return saveLock!=INVALID_HANDLE_VALUE;
}
static int flush_save(void){
 if(saveLock==INVALID_HANDLE_VALUE)return 0;
 unsigned char *p=flash();
 if(p&&memcmp(p,original,SAVE_SIZE)){
  if(write_file(battery,p,SAVE_SIZE))memcpy(original,p,SAVE_SIZE);
  else{
   if(!hidden){paused=1;title();MessageBoxW(win,L"存档写入失败，请检查目录可用空间。",L"Shiny Pilot",MB_OK|MB_ICONWARNING);}
   return 0;
  }
 }
 return p!=NULL;
}
static void export_request(HWND game){
 const char *s=getenv("PILOT_SAVE_OWNER");
 DWORD pid=s?strtoul(s,NULL,10):0;
 HANDLE owner=pid?OpenProcess(SYNCHRONIZE,FALSE,pid):NULL;
 if(owner){
  int alive=WaitForSingleObject(owner,0)==WAIT_TIMEOUT;
  CloseHandle(owner);
  wchar_t dest[2600];
  DWORD n=GetEnvironmentVariableW(L"PILOT_SAVE_REQUEST",dest,2600);
  if(alive&&n&&n<2600){
   AllowSetForegroundWindow(pid);
   if(write_file(dest,&game,sizeof game))return;
  }
 }
 MessageBoxW(game,L"请先在游戏内保存，然后回到 Shiny Pilot 点击「一键导出存档」。",L"Shiny Pilot",MB_OK);
}
static void binding(int i){
 wchar_t name[64],keyname[128],label[256];
 swprintf(name,64,L"Key%d",i);
 if(rebind==i){swprintf(label,256,L"%d",vk[i]);WritePrivateProfileStringW(L"mGBA",name,label,ini);}
 else vk[i]=GetPrivateProfileIntW(L"mGBA",name,vk[i],ini);
 int scan=MapVirtualKeyW(vk[i],MAPVK_VK_TO_VSC_EX);
 if(!GetKeyNameTextW(((scan&255)<<16)|((scan>255)?1<<24:0),keyname,128))swprintf(keyname,128,L"VK %d",vk[i]);
 swprintf(label,256,L"%hs\t%ls",names[i],keyname);
 ModifyMenuW(GetSubMenu(GetMenu(win),1),100+i,MF_BYCOMMAND|MF_STRING,100+i,label);
}
/* A single optional strip below the viewport. No bridge commands, disk
 * polling or frame stepping. Destroy both timer and control when disabled. */
#define TRACK_ROAMER 40205
static HWND tracker;
static HFONT trackerFont;
static int sameRoute;
static int trackHeight(int height) { return tracker && height >= 100 ? 54 : 0; }
static void refreshTracker(HWND h){
 RECT r;GetClientRect(h,&r);
 wchar_t text[192],old[192];
 int same=0;
 if(bridge&&!passive)wcscpy(text,L"自动操作结束后恢复游走追踪");
 else same=roamerText(code,text,192,r.right<480);
 GetWindowTextW(tracker,old,192);
 if(sameRoute!=same||wcscmp(old,text)){
  sameRoute=same;SetWindowTextW(tracker,text);
  InvalidateRect(tracker,NULL,FALSE);
 }
}
static void layoutTracker(HWND h){
 RECT r;GetClientRect(h,&r);
 int height=trackHeight(r.bottom);
 MoveWindow(tracker,0,r.bottom-height,r.right,height,TRUE);
 refreshTracker(h);
}
static void toggleTracker(HWND h){
 if(tracker){
  KillTimer(h,TRACK_ROAMER);
  DestroyWindow(tracker);tracker=NULL;
  DeleteObject(trackerFont);trackerFont=NULL;
 }else{
  tracker=CreateWindowW(L"STATIC",L"",WS_CHILD|WS_VISIBLE|SS_OWNERDRAW,
      0,0,0,0,h,(HMENU)(INT_PTR)TRACK_ROAMER,GetModuleHandleW(NULL),NULL);
  if(!tracker)return;
  trackerFont=CreateFontW(-15,0,0,0,FW_NORMAL,FALSE,FALSE,FALSE,DEFAULT_CHARSET,
     OUT_DEFAULT_PRECIS,CLIP_DEFAULT_PRECIS,CLEARTYPE_QUALITY,DEFAULT_PITCH,L"Microsoft YaHei UI");
  layoutTracker(h);
  SetTimer(h,TRACK_ROAMER,250,NULL);
 }
 CheckMenuItem(GetSubMenu(GetMenu(h),0),TRACK_ROAMER,MF_BYCOMMAND|(tracker?MF_CHECKED:MF_UNCHECKED));
 InvalidateRect(h,NULL,TRUE);
}
static LRESULT CALLBACK proc(HWND h,UINT m,WPARAM w,LPARAM l){
 switch(m){
 case WM_APP+69:return (!bridge||passive)&&flush_save();
 case WM_TIMER:
  if(w==TRACK_ROAMER&&tracker&&!IsIconic(h))refreshTracker(h);
  break;
 case WM_DRAWITEM:
  if(w==TRACK_ROAMER){
   DRAWITEMSTRUCT *item=(DRAWITEMSTRUCT*)l;
   HDC dc=item->hDC;RECT r=item->rcItem;
   int state=SaveDC(dc);
   SetDCBrushColor(dc,sameRoute?RGB(215,246,232):RGB(238,243,250));
   FillRect(dc,&r,(HBRUSH)GetStockObject(DC_BRUSH));
   SetBkMode(dc,TRANSPARENT);SetTextColor(dc,sameRoute?RGB(0,94,60):RGB(31,52,83));
   SelectObject(dc,trackerFont);
   wchar_t text[192];GetWindowTextW(item->hwndItem,text,192);
   wchar_t *detail=wcsstr(text,L"\r\n");
   UINT flags=DT_CENTER|DT_VCENTER|DT_SINGLELINE|DT_END_ELLIPSIS|DT_NOPREFIX;
   if(detail){
    *detail=0;
    RECT row=r;row.top=r.bottom/2-1;row.bottom-=3;
    DrawTextW(dc,detail+2,-1,&row,flags);
    r.top+=3;r.bottom=r.bottom/2+1;
   }
   DrawTextW(dc,text,-1,&r,flags);
   RestoreDC(dc,state);return TRUE;
  }
  break;
 case WM_PAINT:{
  PAINTSTRUCT ps;HDC dc=BeginPaint(h,&ps);RECT r;GetClientRect(h,&r);
  r.bottom-=trackHeight(r.bottom);
  int a=r.right,b=r.bottom;if(2*a>3*b)a=b*3/2;else b=a*2/3;
  if(ps.fErase)FillRect(dc,&r,(HBRUSH)GetStockObject(BLACK_BRUSH));
  StretchDIBits(dc,(r.right-a)/2,(r.bottom-b)/2,a,b,0,0,240,160,pixels,&bi,DIB_RGB_COLORS,SRCCOPY);EndPaint(h,&ps);return 0;
 }
 case WM_SIZE:if(tracker)layoutTracker(h);InvalidateRect(h,NULL,TRUE);return 0;
 case WM_CLOSE:closing=1;return 0;
 case WM_KILLFOCUS:keys=0;fastkey=0;break;
 case WM_KEYDOWN:case WM_KEYUP:{
  int down=m==WM_KEYDOWN;
  if(rebind>=0&&down){if(w!=VK_ESCAPE&&w!=VK_F6&&w!='P'&&w!=VK_SPACE){vk[rebind]=(int)w;binding(rebind);}rebind=-1;title();return 0;}
  if(w=='P'&&down&&!(l&(1<<30))){if(paused||!bridge||passive){paused=!paused;title();}return 0;}
  if(w==VK_SPACE)fastkey=down;
  for(int i=0;i<12;i++)if(vk[i]&&w==vk[i]){if(down)keys|=1u<<i;else keys&=~(1u<<i);}return 0;
 }
 case WM_COMMAND:{
  int id=LOWORD(w);
  if(id==TRACK_ROAMER){toggleTracker(h);return 0;}
  if(id==40204){export_request(h);return 0;}
  if(id==40467){if(bridge)stop=1;begin=1;paused=0;}
  if(id==40468){stop=1;paused=0;keys=joy=0;fastkey=0;}
  if(id==40017)fast=!fast;
  if(id==40203){sound=!sound;CheckMenuItem(GetMenu(h),40203,MF_BYCOMMAND|(sound?MF_CHECKED:MF_UNCHECKED));}
  if(id==40201&&(!bridge||passive||paused)){paused=!paused;title();}
  if(id==40202){MessageBoxW(win,L"方向键移动，Z 确认，X 取消，A / S 对应 L / R。\nEnter 开始，退格选择，空格加速，P 暂停或继续。\n在「键位」里点对应按钮，再按新键。",L"mGBA",MB_OK);}
  if(id>=100&&id<112){rebind=id-100;keys=0;title();}
  return 0;
 }
 default:break;
 }
 return DefWindowProcW(h,m,w,l);
}
static void pump(void){MSG msg;while(PeekMessageW(&msg,NULL,0,0,PM_REMOVE)){TranslateMessage(&msg);DispatchMessageW(&msg);}}
static bool env(unsigned cmd,void *v){
 switch(cmd&65535){
 case 3:*(bool*)v=true;return true;
 case 10:fmt=*(unsigned*)v;return fmt<=2;
 default:return false;
 }
}
static void video(const void *src,unsigned w,unsigned h,size_t stride){
 if(!draw||!src||w!=240||h!=160)return;
 for(unsigned y=0;y<h;y++){
  const uint16_t *row=(const uint16_t*)((const char*)src+y*stride);
  for(int x=0;x<240;x++){
   unsigned c=row[x],r=(c>>(fmt==2?11:10))&31,g=(c>>5)&(fmt==2?63:31),b=c&31;
   pixels[y*240+x]=fmt==1?((uint32_t*)row)[x]:((r*255/31)<<16)|((g*255/(fmt==2?63:31))<<8)|(b*255/31);
  }
 }
}
// Play only during hand control. The CPU must never block on audio during a search.
static HWAVEOUT wave;
static WAVEHDR headers[6];
static int16_t pcm[6][2*1024];
static unsigned audioSlot;
static void openAudio(void){
 struct retro_system_av_info av;
 retro_get_system_av_info(&av);
 DWORD hz=(DWORD)av.timing.sample_rate;
 WAVEFORMATEX format={WAVE_FORMAT_PCM,2,hz,4*hz,4,16,0};
 if(!hidden&&hz)waveOutOpen(&wave,WAVE_MAPPER,&format,0,0,CALLBACK_NULL);
}
static void closeAudio(void){
 if(!wave)return;
 waveOutReset(wave);
 for(int i=0;i<6;i++)if(headers[i].dwFlags&WHDR_PREPARED)waveOutUnprepareHeader(wave,&headers[i],sizeof(WAVEHDR));
 waveOutClose(wave);wave=NULL;
}
static void audio(int16_t l,int16_t r){}
static size_t audioBatch(const int16_t *d,size_t n){
 if(!wave||!manualAudio||!sound||n==0||n>1024)return n;
 WAVEHDR *h=headers+audioSlot;
 if(h->dwFlags&WHDR_INQUEUE)return n;
 if(h->dwFlags&WHDR_PREPARED)waveOutUnprepareHeader(wave,h,sizeof(*h));
 memset(h,0,sizeof(*h));h->lpData=(LPSTR)pcm[audioSlot];
 h->dwBufferLength=(DWORD)n*4;memcpy(h->lpData,d,n*4);
 if(waveOutPrepareHeader(wave,h,sizeof(*h))==MMSYSERR_NOERROR)waveOutWrite(wave,h,sizeof(*h));
 audioSlot=(audioSlot+1)%6;
 return n;
}
static void poll(void){}
static int16_t input(unsigned p,unsigned dev,unsigned i,unsigned id){
 if(p||dev!=1)return 0;lag=0;return id==256?joy:id<16?(joy>>id)&1:0;
}
static void step(int manual){
 pump();while(paused&&!closing&&!stop){Sleep(8);pump();}
 if(closing||stop)return;
 int quick=manual?fastkey:1;
 double t=seconds();if(!quick&&!hidden){
  if(deadline<t-0.05||deadline>t+0.05)deadline=t;
  while(t<deadline){Sleep(1);pump();t=seconds();}deadline+=1./59.7275;
 }else deadline=t;
 if(manual)joy=keys;
 draw=!quick||t-lastDraw>0.034||hidden;
 manualAudio=manual&&!quick;
 lag=1;retro_run();frames++;
 if(draw&&!hidden){InvalidateRect(win,NULL,FALSE);lastDraw=t;}
 if(manual&&frames%20==0)flush_save();
}

static int advance(lua_State *L){
 step(passive);if(stop||closing)return luaL_error(L,"closed");
 return 0;
}
static int readbyte(lua_State*L){lua_pushinteger(L,pilot_read((uint32_t)luaL_checkinteger(L,1)));return 1;}
static int count(lua_State*L){lua_pushinteger(L,frames);return 1;}
static int zero(lua_State*L){lua_pushinteger(L,0);return 1;}
static int lagged(lua_State*L){lua_pushboolean(L,lag);return 1;}
static int idle(lua_State*L){passive=lua_toboolean(L,1);if(passive)return advance(L);pump();if(stop||closing)return luaL_error(L,"closed");Sleep(1);return 0;}
static int getkeys(lua_State*L){lua_newtable(L);lua_pushboolean(L,(GetForegroundWindow()==win&&GetAsyncKeyState(VK_F6)<0));lua_setfield(L,-2,"F6");return 1;}
static int setinput(lua_State*L){
 joy=0;passive=0;
 for(int i=0;i<12;i++){if(!names[i][0])continue;lua_getfield(L,2,names[i]);if(lua_toboolean(L,-1))joy|=1<<i;lua_pop(L,1);}return 0;
}
static int pauselua(lua_State*L){
 if(lua_toboolean(L,1)){
  char path[3200];snprintf(path,sizeof(path),"%s\\ipc\\%s",ipc,"pause.req");
  paused=1;title();
  while(paused&&!stop&&!closing){Sleep(20);pump();if(lua_isstring(L,2)&&GetFileAttributesA(lua_tostring(L,2))==INVALID_FILE_ATTRIBUTES)break;}
  paused=0;title();
 }else{paused=0;passive=1;keys=0;joy=0;title();}
 return 0;
}
static int clocklua(lua_State*L){
 if(lua_toboolean(L,1)){
  if(strncmp(code,"AXV",3)&&strncmp(code,"AXP",3))return luaL_error(L,"RTC unsupported");
  long long current=time(NULL)/60;
  if(minute<current)minute=current;
  ++minute;
  pilot_clock(minute*60+3);lua_pushnumber(L,(lua_Number)minute);return 1;
 }
 pilot_clock(0);return 0;
}
static int noop(lua_State*L){return 0;}
static int create(lua_State*L){int n=luaL_optint(L,1,0);lua_newtable(L);lua_pushinteger(L,n);lua_setfield(L,-2,"id");return 1;}
struct StateHeader {char magic[4],rom[4];uint32_t frame,len;};
static int state(lua_State*L,int saving){
 luaL_checktype(L,1,LUA_TTABLE);lua_getfield(L,1,"id");int id=lua_tointeger(L,-1);lua_pop(L,1);
 wchar_t path[2800];swprintf(path,2800,L"%ls\\save\\%ls%d.sgm",dir,stem,id);
 struct StateHeader h;size_t size=retro_serialize_size(),total=sizeof h+size;
 if(!size||size>4*1024*1024)return luaL_error(L,"invalid mGBA state size");
 if(saving){
  memcpy(h.magic,"SPM1",4);memcpy(h.rom,code,4);h.frame=frames;h.len=(uint32_t)size;
  char *buf=malloc(total);if(!buf)return luaL_error(L,"out of memory");memcpy(buf,&h,sizeof h);
  int ok=retro_serialize(buf+sizeof h,size);
  if(ok&&id)ok=write_file(path,buf,total);
  if(ok&&!id){lua_pushlstring(L,buf,total);lua_setfield(L,1,"data");}
  free(buf);if(!ok)return luaL_error(L,"mGBA save failed");
 }else{
  char*buf=NULL;const char*data=NULL;size_t len=0;
  if(id){
   FILE*f=_wfopen(path,L"rb");if(!f)return luaL_error(L,"missing state %d",id);
   fseek(f,0,SEEK_END);long n=ftell(f);rewind(f);
   if(n>=(long)sizeof h&&n<5*1024*1024){buf=malloc(n);if(buf)len=fread(buf,1,n,f);}fclose(f);data=buf;
  }else{lua_getfield(L,1,"data");data=lua_tolstring(L,-1,&len);}
  int ok=data&&len>=sizeof h;
  if(ok){memcpy(&h,data,sizeof h);ok=!memcmp(h.magic,"SPM1",4)&&!memcmp(h.rom,code,4)&&h.len==len-sizeof h&&retro_unserialize(data+sizeof h,h.len);}
  free(buf);if(!ok)return luaL_error(L,"incompatible mGBA state %d",id);
  frames=h.frame;pilot_clock(0);
 }
 return 0;
}
static int save(lua_State*L){return state(L,1);}
static int load(lua_State*L){return state(L,0);}
static int shot(lua_State*L){
 luaL_Buffer s;luaL_buffinit(L,&s);
 unsigned char head[11]={255,254,0,240,0,160,1,255,255,255,255};luaL_addlstring(&s,(char*)head,11);
 for(int i=0;i<38400;i++){unsigned c=pixels[i];char p[4]={0,(char)(c>>16),(char)(c>>8),(char)c};luaL_addlstring(&s,p,4);}
 luaL_pushresult(&s);return 1;
}
static void runbridge(void){
 lua_State *L=luaL_newstate();luaL_openlibs(L);
 const luaL_Reg e[]={{"frameadvance",advance},{"framecount",count},{"lagcount",zero},{"lagged",lagged},{"pause",pauselua},{"speedmode",noop},{"idle",idle},{"clock",clocklua},{NULL,NULL}},
  j[]={{"set",setinput},{NULL,NULL}},m[]={{"readbyte",readbyte},{NULL,NULL}},
  s[]={{"create",create},{"save",save},{"load",load},{NULL,NULL}},
  k[]={{"get",getkeys},{NULL,NULL}},g[]={{"text",noop},{"register",noop},{"gdscreenshot",shot},{NULL,NULL}};
 luaL_register(L,"emu",e);luaL_register(L,"joypad",j);luaL_register(L,"memory",m);
 luaL_register(L,"savestate",s);luaL_register(L,"input",k);luaL_register(L,"gui",g);
 lua_settop(L,0);begin=stop=passive=paused=0;bridge=1;keys=joy=0;title();
 if(luaL_dofile(L,luaPath)&&!stop&&!closing){
  char path[3200];snprintf(path,sizeof(path),"%s\\bridge-error.txt",ipc);
  FILE*f=fopen(path,"ab");if(f){fprintf(f,"%s\n",lua_tostring(L,-1));fclose(f);}
 }
 pilot_clock(0);lua_close(L);stop=bridge=paused=0;keys=joy=0;passive=1;title();
}
int WINAPI wWinMain(HINSTANCE inst,HINSTANCE prev,LPWSTR arg,int show){
 int argc;wchar_t**args=CommandLineToArgvW(GetCommandLineW(),&argc);
 if(argc<2||!GetEnvironmentVariableA("GBA_AGENT_IPC_BASE",ipc,sizeof(ipc)))return 1;
 snprintf(luaPath,sizeof(luaPath),"%s\\lua_bridge.lua",ipc);
 hidden=getenv("GBA_AGENT_BACKGROUND")&&!strcmp(getenv("GBA_AGENT_BACKGROUND"),"1");
 GetModuleFileNameW(NULL,dir,2047);*wcsrchr(dir,'\\')=0;
 swprintf(ini,2200,L"%ls\\vba.ini",dir);
 wchar_t*leaf=wcsrchr(args[1],'\\');leaf=leaf?leaf+1:args[1];if(wcslen(leaf)>240)return 2;
 wcscpy(stem,leaf);if(wcsrchr(stem,'.'))*wcsrchr(stem,'.')=0;
 swprintf(battery,2600,L"%ls\\battery\\%ls.sav",dir,stem);
 if(!claim_save())return GetLastError()==ERROR_SHARING_VIOLATION?10:11;
 FILE*f=_wfopen(args[1],L"rb");if(!f)return 3;
 fseek(f,0,SEEK_END);long len=ftell(f);rewind(f);
 if(len<1024||len>33554432)return 4;
 unsigned char*rom=malloc(len);if(!rom||fread(rom,1,len,f)!=len)return 5;fclose(f);memcpy(code,rom+172,4);
 retro_set_environment(env);retro_set_video_refresh(video);retro_set_input_poll(poll);retro_set_input_state(input);retro_set_audio_sample(audio);retro_set_audio_sample_batch(audioBatch);
 retro_init();struct retro_game_info game={"game.gba",rom,len,NULL};
 if(!retro_load_game(&game))return 6;unsigned char*data=flash();if(!data)return 7;
 memset(data,255,SAVE_SIZE);f=_wfopen(battery,L"rb");if(f){size_t n=fread(data,1,SAVE_SIZE,f);fclose(f);if(n!=SAVE_SIZE&&n!=65536)return 8;}memcpy(original,data,SAVE_SIZE);
 WNDCLASSW wc={0};wc.lpfnWndProc=proc;wc.hInstance=inst;wc.hCursor=LoadCursor(NULL,IDC_ARROW);wc.lpszClassName=L"ShinyPilotMgba";wc.hbrBackground=GetStockObject(BLACK_BRUSH);
 RegisterClassW(&wc);
 HMENU menu=CreateMenu(),opts=CreatePopupMenu(),map=CreatePopupMenu();
 AppendMenuW(opts,MF_STRING,40201,L"暂停 / 继续\tP");AppendMenuW(opts,MF_STRING,40202,L"操作说明");
 AppendMenuW(opts,MF_STRING,40204,L"导出存档…");
 AppendMenuW(opts,MF_STRING,TRACK_ROAMER,L"游走追踪");
 AppendMenuW(opts,MF_STRING|MF_CHECKED,40203,L"游戏声音");openAudio();
 AppendMenuW(opts,MF_STRING,40468,L"停止自动操作");
 AppendMenuW(menu,MF_POPUP,(UINT_PTR)opts,L"游戏");AppendMenuW(menu,MF_POPUP,(UINT_PTR)map,L"键位");
 for(int i=0;i<12;i++)if(names[i][0])AppendMenuW(map,MF_STRING,100+i,L"");
 RECT rect={0,0,720,480};AdjustWindowRect(&rect,WS_OVERLAPPEDWINDOW,TRUE);
 bi.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);bi.bmiHeader.biWidth=240;bi.bmiHeader.biHeight=-160;bi.bmiHeader.biPlanes=1;bi.bmiHeader.biBitCount=32;
 win=CreateWindowW(wc.lpszClassName,L"mGBA",WS_OVERLAPPEDWINDOW|WS_CLIPCHILDREN,CW_USEDEFAULT,CW_USEDEFAULT,rect.right-rect.left,rect.bottom-rect.top,NULL,menu,inst,NULL);
 if(!win)return 9;
 for(int i=0;i<12;i++)if(names[i][0])binding(i);
 title();ShowWindow(win,hidden?SW_SHOWNOACTIVATE:SW_SHOWNORMAL);
 LARGE_INTEGER fr;QueryPerformanceFrequency(&fr);freq=fr.QuadPart;timeBeginPeriod(1);
 while(!closing){pump();if(begin)runbridge();else{stop=0;step(1);}}
 flush_save();if(saveLock!=INVALID_HANDLE_VALUE)CloseHandle(saveLock);
 if(tracker)toggleTracker(win);
 closeAudio();timeEndPeriod(1);DestroyWindow(win);retro_unload_game();retro_deinit();free(rom);return 0;
}
