#pragma once
// Value-only native V4 writer. No game, Python, queue or thread dependency.
#include <windows.h>
#include <wincrypt.h>
#include <string.h>
#include <wchar.h>
#include "AutoSaveUnitCombat.h"
#pragma comment(lib, "advapi32.lib")

namespace AutoSaveWriter {
enum { MAX_PATH_CHARS=2048, MAX_SHELL=4*1024*1024, MAX_CHECKSUM=128*1024 };
typedef struct ZStream {
    const unsigned char *next_in;
    unsigned avail_in;
    unsigned long total_in;
    unsigned char *next_out;
    unsigned avail_out;
    unsigned long total_out;
    char *msg;
    void *state, *alloc, *release, *opaque;
    int data_type;
    unsigned long adler, reserved;
} ZStream;
typedef int (__cdecl *ZInit)(ZStream*, int, const char*, int);
typedef int (__cdecl *ZDeflate)(ZStream*, int);
typedef int (__cdecl *ZEnd)(ZStream*);
static const unsigned char marker[] = {
    0x78,0x01,0x00,0x0f,0x00,0xf0,0xff,0x43,0x32,0x43,0x2d,0x52,0x41,0x57,
    0x2d,0x53,0x41,0x56,0x45,0x2d,0x56,0x31,0x00,0x00,0x00,0xff,0xff
};
static int write_all(HANDLE file, const void* data, DWORD size)
{
    DWORD n;
    return WriteFile(file, data, size, &n, NULL) && n == size;
}
static int read_all(HANDLE file, void* data, DWORD size)
{
    DWORD n;
    return ReadFile(file, data, size, &n, NULL) && n == size;
}
inline int add_suffix(WCHAR* out,const WCHAR* prefix,const WCHAR* suffix)
{
    if(wcslen(prefix)+wcslen(suffix)>=MAX_PATH_CHARS)return 0;
    wcscpy(out,prefix);wcscat(out,suffix);return 1;
}
struct Codec {
    ZInit init; ZDeflate deflate; ZEnd end;
    const char* (__cdecl *version)(void);
};
// The caller owns these immutable bytes and paths until write() completes.
struct Snapshot {
    WCHAR raw[MAX_PATH_CHARS],target[MAX_PATH_CHARS];
    const unsigned char *shell,*rollup;
    DWORD shellBytes,checksumBytes,keep;
    unsigned __int64 rawBytes;
    int level;
    AutoSaveUnitCombat::Metadata unitCombat;
};
inline int digest(HCRYPTPROV provider, const void* data, DWORD size, char out[32])
{
    HCRYPTHASH hash;
    BYTE bytes[16];
    DWORD n = sizeof(bytes), i;
    static const char hex[] = "0123456789abcdef";
    if (!CryptCreateHash(provider, CALG_MD5, 0, 0, &hash)) return 0;
    if (!CryptHashData(hash, (const BYTE*)data, size, 0) || !CryptGetHashParam(hash, HP_HASHVAL, bytes, &n, 0)) {
        CryptDestroyHash(hash); return 0;
    }
    CryptDestroyHash(hash);
    for (i=0; i<16; ++i) {out[2*i]=hex[bytes[i]>>4];out[2*i+1]=hex[bytes[i]&15];}
    return 1;
}
inline int hash_finish(HCRYPTHASH hash, char out[32])
{
    BYTE bytes[16]; DWORD n=16, i;
    static const char hex[]="0123456789abcdef";
    if (!CryptGetHashParam(hash, HP_HASHVAL, bytes, &n, 0)) return 0;
    for(i=0;i<16;++i){out[2*i]=hex[bytes[i]>>4];out[2*i+1]=hex[bytes[i]&15];}
    return 1;
}
inline DWORD integer(const unsigned char* p) { DWORD n; memcpy(&n,p,4); return n; }
inline int skip_string(const unsigned char* shell, DWORD size, DWORD* at)
{
    DWORD n;
    if (*at > size || size-*at < 4) return 0;
    n=integer(shell+*at); *at+=4;
    if(n>size-*at)return 0;
    *at+=n; return 1;
}
inline int body_offset(const unsigned char* shell, DWORD size, DWORD* at)
{
    DWORD i,n;
    *at=4;
    if(size<44 || integer(shell)!=302 || !skip_string(shell,size,at) || !skip_string(shell,size,at))return 0;
    if(*at>size-4)return 0;
    *at+=4;
    for(i=0;i<5;++i)if(!skip_string(shell,size,at))return 0;
    if(*at>size-4)return 0;
    n=integer(shell+*at); *at+=4;
    if(n>size-*at || size-*at-n<4)return 0;
    *at+=n+4;
    return size-*at>=sizeof(marker)+8 && integer(shell+*at)==sizeof(marker) &&
        !memcmp(shell+*at+4,marker,sizeof(marker)) && integer(shell+*at+4+sizeof(marker))==0;
}
inline int block(HANDLE output,HCRYPTHASH hash,const unsigned char* data,DWORD size)
{
    return write_all(output,&size,4) && write_all(output,data,size) && CryptHashData(hash,data,size,0);
}
// Read the compact spool without loading it into the x86 address space.
struct RawSource {
    HANDLE input;
    unsigned __int64 left;
    RawSource(HANDLE f,unsigned __int64 size):input(f),left(size){}
    bool read(unsigned char* data,unsigned capacity,unsigned& got) {
        got=left>capacity?capacity:(unsigned)left;
        if(got&&!read_all(input,data,got))return false;
        left-=got;return true;
    }
};
inline bool compress_chunk(const Codec& codec,HANDLE output,HCRYPTHASH hash,ZStream& stream,
                           unsigned char* out,unsigned outSize,const unsigned char* data,unsigned n){
    stream.next_in=data;stream.avail_in=n;
    while(stream.avail_in){
        if(codec.deflate(&stream,0)!=0)return false;
        if(!stream.avail_out){
            if(!block(output,hash,out,outSize))return false;
            stream.next_out=out;stream.avail_out=outSize;
        }
    }
    return true;
}
// Reassemble the original 64 KiB input chunks as the expander emits segments.
struct SparseSink {
    const Codec& codec;HANDLE output;HCRYPTHASH hash;ZStream& stream;
    unsigned char *in,*out;unsigned capacity,used;
    SparseSink(const Codec& c,HANDLE f,HCRYPTHASH h,ZStream& s,unsigned char* i,unsigned char* o,unsigned cap)
        :codec(c),output(f),hash(h),stream(s),in(i),out(o),capacity(cap),used(0){}
    bool flush(){
        if(used&&!compress_chunk(codec,output,hash,stream,out,capacity,in,used))return false;
        used=0;return true;
    }
    bool write(const unsigned char* data,unsigned n){
        while(n){
            unsigned copy=capacity-used;if(copy>n)copy=n;
            memcpy(in+used,data,copy);used+=copy;data+=copy;n-=copy;
            if(used==capacity&&!flush())return false;
        }
        return true;
    }
};
inline int compress_body(const Codec& codec,HCRYPTPROV provider,HANDLE input,HANDLE output,int level,unsigned __int64 expected,char md5[32],
                         const AutoSaveUnitCombat::Metadata* sparse=NULL)
{
    unsigned char in[65536],out[65536];
    HCRYPTHASH hash=0;
    ZStream stream;
    DWORD n, used;
    unsigned __int64 left=expected;
    int initialized=0, ok=0, result;
    memset(&stream,0,sizeof(stream));
    if(!CryptCreateHash(provider,CALG_MD5,0,0,&hash))goto done;
    if(codec.init(&stream,level,codec.version(),sizeof(stream))!=0)goto done;
    initialized=1; stream.next_out=out; stream.avail_out=sizeof(out);
    if(sparse&&sparse->frames){
        RawSource source(input,expected);
        SparseSink sink(codec,output,hash,stream,in,out,sizeof(in));
        if(!AutoSaveUnitCombat::expand(*sparse,source,sink)||!sink.flush())goto done;
    }else for(;;){
        if(!left)break;
        n=left>sizeof(in)?sizeof(in):(DWORD)left;
        if(!read_all(input,in,n))goto done;
        left-=n;
        if(!compress_chunk(codec,output,hash,stream,out,sizeof(out),in,n))goto done;
    }
    /* BtS ends its native stream with Z_SYNC_FLUSH, not Z_FINISH. */
    for(;;){
        result=codec.deflate(&stream,2);
        if(result!=0 && result!=-5)goto done;
        used=sizeof(out)-stream.avail_out;
        if(used && !block(output,hash,out,used))goto done;
        if(stream.avail_out)break;
        stream.next_out=out;stream.avail_out=sizeof(out);
    }
    ok=hash_finish(hash,md5);
done:
    /* The native stream deliberately has no Z_FINISH trailer. zlib reports
       Z_DATA_ERROR on freeing that unfinished deflater after a valid flush. */
    if(initialized){result=codec.end(&stream);if(result!=0&&result!=-3)ok=0;}
    if(hash)CryptDestroyHash(hash);
    return ok;
}

inline int numeric_autosave(const WCHAR* name)
{
    const WCHAR* p;
    if(wcsncmp(name,L"AutoSave_",9))return 0;
    p=name+9;
    if(*p<L'0'||*p>L'9')return 0;
    while(*p>=L'0'&&*p<=L'9')++p;
    return !wcscmp(p,L".CivBeyondSwordSave") ||
        (!wcsncmp(p,L" - ",3) && wcslen(p)>=wcslen(L".CivBeyondSwordSave") &&
         !wcscmp(p+wcslen(p)-wcslen(L".CivBeyondSwordSave"),L".CivBeyondSwordSave"));
}
inline void prune(const WCHAR* output,DWORD keep)
{
    WCHAR directory[MAX_PATH_CHARS],pattern[MAX_PATH_CHARS],oldest[MAX_PATH_CHARS],path[MAX_PATH_CHARS];
    WCHAR* slash;
    WIN32_FIND_DATAW entry;
    FILETIME oldest_time;
    HANDLE find;
    DWORD count;
    if(!keep)return;
    wcscpy(directory,output);slash=wcsrchr(directory,L'\\');if(!slash)return;*slash=0;
    if(!add_suffix(pattern,directory,L"\\AutoSave_*.CivBeyondSwordSave"))return;
    for(;;){
        count=0;oldest[0]=0;oldest_time.dwHighDateTime=oldest_time.dwLowDateTime=0xffffffff;
        find=FindFirstFileW(pattern,&entry);
        if(find==INVALID_HANDLE_VALUE)return;
        do{
            if((entry.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY)||!numeric_autosave(entry.cFileName))continue;
            ++count;
            if(CompareFileTime(&entry.ftLastWriteTime,&oldest_time)<0 ||
                (!CompareFileTime(&entry.ftLastWriteTime,&oldest_time)&&wcscmp(entry.cFileName,oldest)<0)){
                oldest_time=entry.ftLastWriteTime;wcscpy(oldest,entry.cFileName);
            }
        }while(FindNextFileW(find,&entry));
        FindClose(find);
        if(count<=keep||!oldest[0]||!add_suffix(path,directory,L"\\")||
            wcslen(path)+wcslen(oldest)>=MAX_PATH_CHARS)return;
        wcscat(path,oldest);
        if(!DeleteFileW(path))return;
    }
}


inline bool write(const Snapshot& s,const Codec& codec)
{
    HCRYPTPROV provider=0;
    HANDLE input=INVALID_HANDLE_VALUE,output=INVALID_HANDLE_VALUE;
    WCHAR temp[MAX_PATH_CHARS];
    DWORD body=0,zero=0,tail=0;
    LARGE_INTEGER size;
    char hash[32];
    unsigned char *shell=NULL,*rollup=NULL;
    bool ok=false,created=false;
    if(!codec.init||!codec.deflate||!codec.end||!codec.version||!s.shell||!s.rollup||
       s.level<-1||s.level>9||!s.rawBytes||s.shellBytes<44||s.shellBytes>MAX_SHELL||
       s.checksumBytes<76||s.checksumBytes>MAX_CHECKSUM||
       !add_suffix(temp,s.target,L".c2c-pending")||!wcscmp(s.raw,temp)||!wcscmp(s.raw,s.target))return false;
    if(!CryptAcquireContextW(&provider,NULL,NULL,PROV_RSA_FULL,CRYPT_VERIFYCONTEXT))goto done;
    shell=(unsigned char*)HeapAlloc(GetProcessHeap(),0,s.shellBytes);
    rollup=(unsigned char*)HeapAlloc(GetProcessHeap(),0,s.checksumBytes);
    if(!shell||!rollup)goto done;
    memcpy(shell,s.shell,s.shellBytes);memcpy(rollup,s.rollup,s.checksumBytes);
    if(!body_offset(shell,s.shellBytes,&body)||s.shellBytes<36||integer(shell+s.shellBytes-36)!=32||
       memcmp(rollup+s.checksumBytes-4,"\x4d\xe6\x40\xbb",4)||
       integer(rollup+s.checksumBytes-76)!=32||integer(rollup+s.checksumBytes-40)!=32||
       !digest(provider,rollup,s.checksumBytes,hash)||memcmp(hash,shell+s.shellBytes-32,32)||
       !digest(provider,marker,sizeof(marker),hash)||memcmp(hash,rollup+s.checksumBytes-72,32))goto done;
    tail=body+4+sizeof(marker);
    if(s.shellBytes<tail+4+36)goto done;
    input=CreateFileW(s.raw,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_FLAG_SEQUENTIAL_SCAN,NULL);
    if(input==INVALID_HANDLE_VALUE||!GetFileSizeEx(input,&size)||(unsigned __int64)size.QuadPart!=s.rawBytes)goto done;
    output=CreateFileW(temp,GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(output==INVALID_HANDLE_VALUE)goto done;
    created=true;
    if(!write_all(output,shell,body)||!compress_body(codec,provider,input,output,s.level,s.rawBytes,hash,&s.unitCombat))goto done;
    memcpy(rollup+s.checksumBytes-72,hash,32);
    if(!digest(provider,rollup,s.checksumBytes,hash))goto done;
    memcpy(shell+s.shellBytes-32,hash,32);
    if(!write_all(output,&zero,4)||!write_all(output,shell+tail+4,s.shellBytes-tail-4)||!FlushFileBuffers(output))goto done;
    CloseHandle(output);output=INVALID_HANDLE_VALUE;
    if(!MoveFileExW(temp,s.target,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))goto done;
    ok=true;prune(s.target,s.keep);
done:
    if(input!=INVALID_HANDLE_VALUE)CloseHandle(input);
    if(output!=INVALID_HANDLE_VALUE)CloseHandle(output);
    if(shell)HeapFree(GetProcessHeap(),0,shell);
    if(rollup)HeapFree(GetProcessHeap(),0,rollup);
    if(provider)CryptReleaseContext(provider,0);
    if(!ok&&created)DeleteFileW(temp);
    return ok;
}
} // namespace AutoSaveWriter
