#pragma once
// Internal sparse spool records, not a save-file format. Values and tag IDs only.
#include <string.h>
#include <vector>

namespace AutoSaveUnitCombat {
enum { FIELDS=7, TOKEN_BYTES=16, HEADER_BYTES=24, ROW_BYTES=FIELDS*8,
       MAX_ROWS=16384, MANIFEST_BYTES=TOKEN_BYTES+4*(FIELDS+2) };
struct Metadata {
    unsigned char token[TOKEN_BYTES];
    unsigned rows, ids[FIELDS], frames;
};
inline void putWord(unsigned char* dst,unsigned value) {
    for(unsigned i=0;i<4;++i)dst[i]=(unsigned char)(value>>(8*i));
}
inline unsigned word(const unsigned char* src) {
    return (unsigned)src[0]|((unsigned)src[1]<<8)|((unsigned)src[2]<<16)|((unsigned)src[3]<<24);
}
inline void manifest(const Metadata& m,unsigned char* out) {
    memcpy(out,m.token,TOKEN_BYTES);putWord(out+TOKEN_BYTES,m.rows);
    for(unsigned i=0;i<FIELDS;++i)putWord(out+TOKEN_BYTES+4*(i+1),m.ids[i]);
    putWord(out+MANIFEST_BYTES-4,m.frames);
}
inline void appendWord(std::vector<unsigned char>& bytes,unsigned value) {
    const size_t pos=bytes.size();bytes.resize(pos+4);putWord(&bytes[pos],value);
}
inline void beginFrame(std::vector<unsigned char>& bytes,const Metadata& m) {
    bytes.clear();bytes.insert(bytes.end(),m.token,m.token+TOKEN_BYTES);
    appendWord(bytes,m.frames);appendWord(bytes,0);
}
// Slot 0 corresponds to the highest UnitCombatTypes index in the legacy loop.
inline bool appendRow(std::vector<unsigned char>& bytes,unsigned slot,const int* values) {
    unsigned mask=0;
    for(unsigned i=0;i<FIELDS;++i)if(values[i])mask|=1u<<i;
    if(!mask)return false;
    appendWord(bytes,slot);appendWord(bytes,mask);
    for(unsigned i=0;i<FIELDS;++i)if(mask&(1u<<i))appendWord(bytes,(unsigned)values[i]);
    return true;
}
inline void endFrame(std::vector<unsigned char>& bytes,unsigned rows) {
    putWord(&bytes[TOKEN_BYTES+4],rows);
}

// Use the actual sparse map, preserving the side effect of the legacy
// findUnitCombatKeyedInfo() calls on valid keys in descending order.
template<class Map> void encodeMap(std::vector<unsigned char>& bytes,const Metadata& m,Map& map) {
    const size_t n=map.size()<m.rows?map.size():m.rows;
    bytes.reserve(HEADER_BYTES+36*n);
    beginFrame(bytes,m);
    unsigned overrides=0;
    typename Map::iterator it=map.end();
    while(it!=map.begin()){
        --it;
        const int type=(int)it->first;
        if(type<0||(unsigned)type>=m.rows)continue;
        const typename Map::mapped_type& info=it->second;
        if(map.size()>32&&info.Empty()){
            typename Map::iterator empty=it++;
            map.erase(empty);continue;
        }
        const int values[FIELDS]={
            info.m_iHealUnitCombatTypeVolume,info.m_iHealUnitCombatTypeAdjacentVolume,
            info.m_iTrapImmunityUnitCombatCount,info.m_iTargetUnitCombatCount,
            info.m_iExtraTrapDisableUnitCombatType,info.m_iExtraTrapAvoidanceUnitCombatType,
            info.m_iExtraTrapTriggerUnitCombatType};
        if(appendRow(bytes,m.rows-1-type,values))++overrides;
    }
    endFrame(bytes,overrides);
}

// Read only the captured spool; retain lookahead across the native read boundary.
template<class Source> class Buffered {
    Source& source;
    unsigned char bytes[65536];
    unsigned at,end;
    bool ok;
public:
    Buffered(Source& s):source(s),at(0),end(0),ok(true){}
    bool ensure(unsigned n) {
        if(!ok)return false;
        if(end-at>=n)return true;
        if(at){memmove(bytes,bytes+at,end-at);end-=at;at=0;}
        while(end<n){
            unsigned got=0;
            if(!source.read(bytes+end,sizeof(bytes)-end,got)||got>sizeof(bytes)-end){ok=false;return false;}
            if(!got)return false;
            end+=got;
        }
        return true;
    }
    const unsigned char* data()const{return bytes+at;}
    unsigned available()const{return end-at;}
    void consume(unsigned n){at+=n;}
    bool good()const{return ok;}
    bool nextWord(unsigned& result){
        if(!ensure(4))return false;
        result=word(data());consume(4);return true;
    }
};
template<class Sink> bool defaults(Sink& sink,const unsigned char* block,unsigned rows) {
    while(rows){
        const unsigned n=rows>64?64:rows;
        if(!sink.write(block,n*ROW_BYTES))return false;
        rows-=n;
    }
    return true;
}
// Nonce and monotonically numbered records make literal bytes distinguishable.
// A duplicate, missing, malformed or out-of-order frame aborts publication.
template<class Source,class Sink> bool expand(const Metadata& m,Source& source,Sink& sink) {
    if(!m.frames||!m.rows||m.rows>MAX_ROWS)return false;
    unsigned char block[64*ROW_BYTES];
    for(unsigned f=0;f<FIELDS;++f){
        if(m.ids[f]>0x7fffffffu)return false;
        for(unsigned j=0;j<f;++j)if(m.ids[f]==m.ids[j])return false;
        putWord(block+f*8,m.ids[f]);putWord(block+f*8+4,0);
    }
    for(unsigned i=1;i<64;++i)memcpy(block+i*ROW_BYTES,block,ROW_BYTES);
    Buffered<Source> in(source);
    unsigned frames=0;
    while(in.ensure(1)){
        if(!in.ensure(TOKEN_BYTES)){
            if(!in.good()||!sink.write(in.data(),in.available()))return false;
            in.consume(in.available());break;
        }
        const unsigned scan=in.available()-TOKEN_BYTES+1;
        const unsigned char* hit=(const unsigned char*)memchr(in.data(),m.token[0],scan);
        const unsigned literal=hit?(unsigned)(hit-in.data()):scan;
        if(literal){
            if(!sink.write(in.data(),literal))return false;
            in.consume(literal);continue;
        }
        if(memcmp(in.data(),m.token,TOKEN_BYTES)){
            if(!sink.write(in.data(),1))return false;
            in.consume(1);continue;
        }
        in.consume(TOKEN_BYTES);
        unsigned ordinal,n;
        if(frames>=m.frames||!in.nextWord(ordinal)||ordinal!=frames||
           !in.nextWord(n)||n>m.rows)return false;
        unsigned next=0;
        for(unsigned i=0;i<n;++i){
            unsigned slot,mask;
            if(!in.nextWord(slot)||slot<next||slot>=m.rows||
               !in.nextWord(mask)||!mask||mask>=(1u<<FIELDS))return false;
            if(!defaults(sink,block,slot-next))return false;
            unsigned char row[ROW_BYTES];memcpy(row,block,ROW_BYTES);
            for(unsigned f=0;f<FIELDS;++f)if(mask&(1u<<f)){
                unsigned value;if(!in.nextWord(value)||!value)return false;
                putWord(row+f*8+4,value);
            }
            if(!sink.write(row,ROW_BYTES))return false;
            next=slot+1;
        }
        if(!defaults(sink,block,m.rows-next))return false;
        ++frames;
    }
    return in.good()&&frames==m.frames;
}
} // namespace AutoSaveUnitCombat
