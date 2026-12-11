"""Compile the actual compatibility read block with poisoned allocations."""
import subprocess
from NativeRegression import ROOT,compile_and_run
old=subprocess.check_output(['git','show','fb4e8951c:Sources/CvPlot.cpp'],cwd=ROOT).decode('utf-8')
new=(ROOT/'Sources/CvPlot.cpp').read_text(encoding='utf-8')
def block(text):
    start=text.index('// @SAVEBREAK EVALUATE')
    return text[start:text.index('// SAVEBREAK@',start)]
code=r'''
#include <algorithm>
#include <vector>
#include <cstring>
#include <cstdlib>
#include <new>
#include <cassert>
#include <cstdio>
// Every newly allocated int begins with a valid nonzero poison value.
void* operator new[](size_t n) throw(std::bad_alloc) {void*p=malloc(n);if(!p)throw std::bad_alloc();memset(p,0x5a,n);return p;}
void operator delete[](void*p) throw(){free(p);}
#define SAFE_DELETE_ARRAY(p) do{delete[]p;p=NULL;}while(0)
#define REMAPPED_CLASS_TYPE_BUILDS 0
#define SAVE_VALUE_TYPE_SHORT_ARRAY 1
#define SAVE_VALUE_TYPE_CLASS_INT_ARRAY 2
struct Globals{int size;int getNumBuildInfos()const{return size;}}GC;
struct Wrapper{
 bool tagged,raw,modern;int count;std::vector<int>mapping,values;
 bool isUsingTaggedFormat()const{return tagged;}
 bool hasElement(const char*,int type)const{return tagged&&(type==1?raw:modern);}
 int getNumClassEnumValues(int)const{return (int)mapping.size();}
 int getNewClassEnumValue(int,int i,bool)const{return mapping[i];}
 void readCount(int*p){*p=count;}
 void readRaw(int n,short*p){if(raw)for(int i=0;i<n;++i)p[i]=(short)values[i];}
 void readClass(int n,int*p){if(modern)for(size_t i=0;i<values.size();++i){int k=tagged?mapping[i]:(int)i;if(k>=0){assert(k<n);p[k]=values[i];}}}
};
#define WRAPPER_READ_DECORATED(w,c,p,n) w.readCount(p)
#define WRAPPER_READ_ARRAY_DECORATED(w,c,n,p,s) w.readRaw(n,p)
#define WRAPPER_READ_CLASS_ARRAY_ALLOW_MISSING(w,c,t,n,p) w.readClass(n,p)
struct Plot{int*m_paiBuildProgress;Plot():m_paiBuildProgress(NULL){}~Plot(){delete[]m_paiBuildProgress;}void before(Wrapper wrapper);void after(Wrapper wrapper);};
'''
code+='void Plot::before(Wrapper wrapper){int iCount=0;'+block(old)+'}\n'
code+='void Plot::after(Wrapper wrapper){int iCount=0;'+block(new)+'}\n'
code+=r'''
unsigned seed=8129;unsigned rnd(unsigned n){seed=1664525*seed+1013904223;return(seed>>8)%n;}
int main(){
 int exposed=0;
 for(int run=0;run<4000;++run){
  GC.size=8+(int)rnd(20);Wrapper w;w.tagged=run%4!=3;w.raw=run%4==0;w.modern=run%4==1||run%4==3;w.count=1+(int)rnd(GC.size/2);
  std::vector<int> expected(GC.size,0);for(int i=0;i<w.count;++i){int k=w.tagged?2*i:i;w.mapping.push_back(k);int v=(int)rnd(100)-50;w.values.push_back(v);if(w.raw||w.modern)expected[k]=std::max(0,v);}
  Plot a,b;a.before(w);b.after(w);bool any=false;
  for(int k=0;k<GC.size;++k){any=any||expected[k]!=0;assert((b.m_paiBuildProgress?b.m_paiBuildProgress[k]:0)==expected[k]);}
  assert((b.m_paiBuildProgress!=NULL)==any);
  if(w.tagged){assert(a.m_paiBuildProgress);assert(a.m_paiBuildProgress[GC.size-1]==0x5a5a5a5a);++exposed;}
 }
 Wrapper zero;zero.tagged=true;zero.raw=zero.modern=false;zero.count=0;Plot empty;empty.after(zero);assert(!empty.m_paiBuildProgress);
 printf("PASS actual plot read block: 4000 raw/class/missing/untagged loads, remapped existing progress preserved, new builds zero, negative values clamped, all-zero arrays pruned; %d old tagged loads retain poisoned new slots\n",exposed);
}
'''
compile_and_run(code,'BuildProgressLoadRegression')
