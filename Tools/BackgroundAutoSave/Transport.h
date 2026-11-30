/* Streaming decoder for the private snapshot protocol, never a save loader. */
#ifndef C2C_AUTOSAVE_TRANSPORT
#define C2C_AUTOSAVE_TRANSPORT
#include "Protocol.h"
typedef struct TransportInput {
    HANDLE file;
    uint64_t left;
    unsigned version, literal_left, rows, entry_count, entry_at, capacity;
    int failed, next_row;
    DWORD row_at;
    int defaults[C2C_COMBAT_FIELDS*2], row[C2C_COMBAT_FIELDS*2];
    C2CUnitCombatEntry* entries;
} TransportInput;

static void transport_init(TransportInput* in,HANDLE file,uint64_t bytes,unsigned version)
{
    memset(in,0,sizeof(*in));in->file=file;in->left=bytes;in->version=version;
    in->next_row=-1;in->row_at=sizeof(in->row);
}
static void transport_close(TransportInput* in)
{
    if(in->entries)HeapFree(GetProcessHeap(),0,in->entries);
}
static int transport_read(TransportInput* in,void* data,DWORD bytes)
{
    if(bytes>in->left || !read_all(in->file,data,bytes)){in->failed=1;return 0;}
    in->left-=bytes;return 1;
}
static int transport_record(TransportInput* in)
{
    uint32_t header[2],n,i,field,previous,remaining;
    if(!transport_read(in,header,sizeof(header)) || header[1]>in->left)goto invalid;
    if(header[0]==C2C_TRANSPORT_BYTES){
        if(!header[1]||header[1]>BUFFER_BYTES)goto invalid;
        in->literal_left=header[1];return 1;
    }
    if(header[0]==C2C_TRANSPORT_COMBAT_TEMPLATE){
        int ids[C2C_COMBAT_FIELDS];
        if(in->rows || header[1]!=4+sizeof(ids) || !transport_read(in,&n,4) ||
            !n || n>C2C_MAX_COMBAT_ROWS || !transport_read(in,ids,sizeof(ids)))goto invalid;
        for(i=0;i<C2C_COMBAT_FIELDS;++i){
            if(ids[i]<0)goto invalid;
            for(field=0;field<i;++field)if(ids[i]==ids[field])goto invalid;
            in->defaults[2*i]=ids[i];in->defaults[2*i+1]=0;
        }
        in->rows=n;return 1;
    }
    if(header[0]!=C2C_TRANSPORT_UNIT_COMBAT || !in->rows || header[1]<4 ||
        header[1]>4+in->rows*sizeof(C2CUnitCombatEntry) || !transport_read(in,&n,4) || n>in->rows)goto invalid;
    remaining=header[1]-4;
    if(n>in->capacity){
        void* p=in->entries ? HeapReAlloc(GetProcessHeap(),0,in->entries,n*sizeof(C2CUnitCombatEntry))
                           : HeapAlloc(GetProcessHeap(),0,n*sizeof(C2CUnitCombatEntry));
        if(!p)goto invalid;
        in->entries=p;in->capacity=n;
    }
    previous=in->rows;
    for(i=0;i<n;++i){
        C2CUnitCombatEntry* entry=&in->entries[i];
        if(remaining<8 || !transport_read(in,&entry->combat,4) || !transport_read(in,&entry->mask,4) ||
            entry->combat<0 || (unsigned)entry->combat>=previous || !entry->mask || entry->mask>=128)goto invalid;
        previous=entry->combat;remaining-=8;
        for(field=0;field<C2C_COMBAT_FIELDS;++field)if(entry->mask & (1u<<field)){
            if(remaining<4 || !transport_read(in,&entry->values[field],4))goto invalid;
            remaining-=4;
        }
    }
    if(remaining)goto invalid;
    in->entry_count=n;in->entry_at=0;in->next_row=in->rows-1;return 1;
invalid:
    in->failed=1;return 0;
}
static int transport_chunk(TransportInput* in,unsigned char* out,DWORD capacity,DWORD* size)
{
    *size=0;
    if(in->version==JOB_VERSION_RAW){
        DWORD n=in->left>capacity ? capacity : (DWORD)in->left;
        if(!transport_read(in,out,n))return 0;
        *size=n;return 1;
    }
    while(*size<capacity){
        DWORD n;
        if(in->row_at<sizeof(in->row)){
            n=sizeof(in->row)-in->row_at;if(n>capacity-*size)n=capacity-*size;
            memcpy(out+*size,(unsigned char*)in->row+in->row_at,n);
            *size+=n;in->row_at+=n;continue;
        }
        if(in->next_row>=0){
            memcpy(in->row,in->defaults,sizeof(in->row));
            if(in->entry_at<in->entry_count && in->entries[in->entry_at].combat==in->next_row){
                const C2CUnitCombatEntry* entry=&in->entries[in->entry_at++];unsigned field;
                for(field=0;field<C2C_COMBAT_FIELDS;++field)
                    if(entry->mask & (1u<<field))in->row[2*field+1]=entry->values[field];
            }
            --in->next_row;in->row_at=0;continue;
        }
        if(in->literal_left){
            n=in->literal_left;if(n>capacity-*size)n=capacity-*size;
            if(!transport_read(in,out+*size,n))return 0;
            in->literal_left-=n;*size+=n;continue;
        }
        if(!in->left)return 1;
        if(!transport_record(in))return 0;
    }
    return 1;
}
#endif
