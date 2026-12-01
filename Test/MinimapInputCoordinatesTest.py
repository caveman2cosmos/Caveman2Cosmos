"""Execute the production mouse/back-buffer conversion for minimap input."""
from NativeFixtureTest import ROOT, function, compile_and_run
actual=function((ROOT/'Sources/Win32.cpp').read_text(),'POINT Win32::getCursorPosInRenderArea(')
code=r'''
#include <cassert>
#include <cstdio>
typedef int HWND;typedef long LONG;
struct POINT{LONG x,y;};struct RECT{LONG left,top,right,bottom;};
HWND window=1;POINT cursor={600,400};RECT client={0,0,1000,600};
bool cursorOK=true,convertOK=true,clientOK=true;
bool GetCursorPos(POINT*p){*p=cursor;return cursorOK;}
bool ScreenToClient(HWND,POINT*p){p->x-=100;p->y-=100;return convertOK;}
bool GetClientRect(HWND,RECT*p){*p=client;return clientOK;}
bool PtInRect(const RECT*r,POINT p){return p.x>=r->left&&p.x<r->right&&p.y>=r->top&&p.y<r->bottom;}
struct Win32{static HWND getToplevelWindow(){return window;}static POINT getCursorPosInRenderArea(int,int);};
'''
checks=r'''
void invalid(int w=2000,int h=1200){POINT p=Win32::getCursorPosInRenderArea(w,h);assert(p.x==-1&&p.y==-1);}
int main(){
 POINT p=Win32::getCursorPosInRenderArea(2000,1200);assert(p.x==1000&&p.y==600);
 cursor={100,100};p=Win32::getCursorPosInRenderArea(2000,1200);assert(p.x==0&&p.y==0);
 cursor={1099,699};p=Win32::getCursorPosInRenderArea(2000,1200);assert(p.x==1998&&p.y==1198);
 cursor={1100,700};invalid();cursor={99,100};invalid();cursor={600,400};
 window=0;invalid();window=1;cursorOK=false;invalid();cursorOK=true;
 convertOK=false;invalid();convertOK=true;clientOK=false;invalid();clientOK=true;
 invalid(0,100);invalid(100,-1);client.right=0;invalid();client.right=1000;
 // Avoid overflow when a large back buffer is scaled from a small client area.
 client.right=100000;cursor.x=100099;p=Win32::getCursorPosInRenderArea(100000,1200);assert(p.x==99999);
 puts("PASS production minimap input: client/back-buffer scaling, window offsets, corners, outside cursor, missing window and overflow-safe multiplication");
}
'''
compile_and_run(code+actual+checks,'MinimapInputCoordinates')
