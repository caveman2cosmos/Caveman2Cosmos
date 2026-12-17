"""Exercise the production sparse codec against CvUnit's dense fallback, without BtS."""
from pathlib import Path
import os, re, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
header = (root/'Sources/CvUnit.h').read_text(encoding='utf-8-sig', errors='replace')
info = header.split('class UnitCombatKeyedInfo\n{', 1)[1].split('\n};', 1)[0]
unit = (root/'Sources/CvUnit.cpp').read_text(encoding='utf-8-sig', errors='replace')
dense = unit.split('void CvUnit::write(', 1)[1].split('for (int iI = combatRows - 1;', 1)[1]
dense = 'for (int iI = combatRows - 1;' + dense.split('if (sparse) wrapper.InitUnitCombatCapture', 1)[0]
wrapper = (root/'Sources/CvTaggedSaveFormatWrapper.cpp').read_text(encoding='utf-8-sig', errors='replace')
init = wrapper.split('::InitUnitCombatCapture(', 1)[1].split('metadata.rows=rows;', 1)[0]
assert re.findall(r'"CvUnit::(\w+)"', init) == re.findall(r', "(\w+)"\);', dense)
source = r'''
#include "AutoSaveUnitCombat.h"
#include <map>
#include <cassert>
#include <climits>
#include <cstdio>
using namespace AutoSaveUnitCombat;
typedef std::vector<unsigned char> Bytes;
typedef int UnitCombatTypes;
class UnitCombatKeyedInfo { INFO_BODY
};
typedef std::map<int,UnitCombatKeyedInfo> Map;
struct Reference {
    Map data;
    Bytes out;
    const UnitCombatKeyedInfo* findUnitCombatKeyedInfo(int key) {
        Map::iterator it=data.find(key);
        if(it==data.end())return NULL;
        if(data.size()>32 && it->second.Empty()){data.erase(it);return NULL;}
        return &it->second;
    }
    void write(int combatRows,const Metadata& m) {
        unsigned field=0;
        #define WRAPPER_WRITE_DECORATED(w,c,v,name) do { \
            unsigned id=m.ids[field++%FIELDS]; int value=(v); \
            const unsigned char* a=(const unsigned char*)&id; out.insert(out.end(),a,a+4); \
            a=(const unsigned char*)&value; out.insert(out.end(),a,a+4); } while(0)
        DENSE_LOOP
        #undef WRAPPER_WRITE_DECORATED
        assert(field==m.rows*FIELDS);
    }
};
struct Input {
    const Bytes& b;size_t pos;unsigned chunk;
    bool read(unsigned char* dst,unsigned cap,unsigned& n){
        n=cap<chunk?cap:chunk;if(n>b.size()-pos)n=(unsigned)(b.size()-pos);
        if(n)memcpy(dst,&b[pos],n);
        pos+=n;return true;
    }
};
struct Output {
    Bytes b;
    bool write(const unsigned char* p,unsigned n){b.insert(b.end(),p,p+n);return true;}
};
bool check(const Metadata& m,const Bytes& b,unsigned chunk,const Bytes* expected=NULL){
    Input in={b,0,chunk};Output out;
    if(!expand(m,in,out))return false;
    return !expected||out.b==*expected;
}
int main(){
    Metadata m={{0xe7,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15},725,{11,31,14,76,4,999,57},0};
    Bytes raw(4194301,0x55),frame;
    Reference ref;ref.out=raw;
    for(int pass=0;pass<128;++pass){
        Map data;
        if(pass) {
            for(int key=-1;key<=725;++key){
                if(pass!=127 && key>43 && key<724)continue;
                UnitCombatKeyedInfo& v=data[key];
                if(key>0 && key<39)continue;
                if(pass&1)v.m_iHealUnitCombatTypeVolume=INT_MIN;
                if(pass&2)v.m_iHealUnitCombatTypeAdjacentVolume=-2;
                if(pass&4)v.m_iTrapImmunityUnitCombatCount=3;
                if(pass&8)v.m_iTargetUnitCombatCount=4;
                if(pass&16)v.m_iExtraTrapDisableUnitCombatType=-5;
                if(pass&32)v.m_iExtraTrapAvoidanceUnitCombatType=6;
                if(pass&64)v.m_iExtraTrapTriggerUnitCombatType=INT_MAX;
            }
            data[20].m_iHealAsDamage=1; // nonempty map entry, all seven fields zero
        }
        ref.data=data;ref.write(m.rows,m);
        encodeMap(frame,m,data);
        assert(data.size()==ref.data.size());
        for(Map::iterator it=data.begin();it!=data.end();++it)assert(ref.data.count(it->first));
        if(!pass)assert(frame.size()==HEADER_BYTES);
        raw.insert(raw.end(),frame.begin(),frame.end());++m.frames;
        raw.insert(raw.end(),m.token,m.token+15);ref.out.insert(ref.out.end(),m.token,m.token+15);
    }
    assert(check(m,raw,65536,&ref.out));assert(check(m,raw,13,&ref.out));
    m.frames=0;Map data;data[0].m_iTargetUnitCombatCount=-3;
    encodeMap(frame,m,data);++m.frames;
    assert(check(m,frame,1));
    for(size_t n=0;n<frame.size();++n)assert(!check(m,Bytes(frame.begin(),frame.begin()+n),7));
    Bytes bad=frame;putWord(&bad[16],1);assert(!check(m,bad,1));
    bad=frame;putWord(&bad[24],m.rows);assert(!check(m,bad,2));
    bad=frame;putWord(&bad[28],128);assert(!check(m,bad,3));
    bad=frame;bad.insert(bad.end(),frame.begin(),frame.end());assert(!check(m,bad,4));
    ++m.frames;assert(!check(m,frame,5));
    puts("PASS: 128 masks, map cleanup, signed extremes, 4 MiB split, short reads, malformed frames");
}
'''.replace('INFO_BODY', info).replace('DENSE_LOOP', dense)
if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        cpp = Path(directory)/'test.cpp'
        cpp.write_text(source, encoding='utf-8')
        if os.name == 'nt':
            exe = Path(directory)/'test.exe'
            cmd = ['cl','/nologo','/EHsc','/O2','/I'+str(root/'Sources'),str(cpp),'/Fe'+str(exe)]
        else:
            exe = Path(directory)/'test'
            cmd = [os.getenv('CXX','g++'),'-std=c++03','-O2','-I',str(root/'Sources'),str(cpp),'-o',str(exe)]
        subprocess.run(cmd, cwd=directory, check=True)
        subprocess.run([str(exe)], check=True)
