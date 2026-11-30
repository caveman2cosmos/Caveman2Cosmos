/* One independent FIFO consumer. Uses the game's existing x86 zlib DLL and
   publishes ordinary V4 saves; no packed records or custom loader. */
#include "Protocol.h"
#include "Transport.h"
#include <wincrypt.h>
#include <shellapi.h>
#include <stdio.h>

static HCRYPTPROV provider;
static ZInit zinit;
static ZDeflate zdeflate;
static ZEnd zend;
static const char* (__cdecl *zversion)(void);

static int digest(const void* data, DWORD size, char out[32])
{
    HCRYPTHASH hash;
    BYTE bytes[16];
    DWORD n = sizeof(bytes), i;
    static const char hex[] = "0123456789abcdef";
    if (!CryptCreateHash(provider, CALG_MD5, 0, 0, &hash)) return 0;
    if (!CryptHashData(hash, data, size, 0) || !CryptGetHashParam(hash, HP_HASHVAL, bytes, &n, 0)) {
        CryptDestroyHash(hash); return 0;
    }
    CryptDestroyHash(hash);
    for (i=0; i<16; ++i) {out[2*i]=hex[bytes[i]>>4];out[2*i+1]=hex[bytes[i]&15];}
    return 1;
}
static int hash_finish(HCRYPTHASH hash, char out[32])
{
    BYTE bytes[16]; DWORD n=16, i;
    static const char hex[]="0123456789abcdef";
    if (!CryptGetHashParam(hash, HP_HASHVAL, bytes, &n, 0)) return 0;
    for(i=0;i<16;++i){out[2*i]=hex[bytes[i]>>4];out[2*i+1]=hex[bytes[i]&15];}
    return 1;
}
static uint32_t integer(const unsigned char* p) { uint32_t n; memcpy(&n,p,4); return n; }
static int skip_string(const unsigned char* shell, DWORD size, DWORD* at)
{
    DWORD n;
    if (*at > size || size-*at < 4) return 0;
    n=integer(shell+*at); *at+=4;
    if(n>size-*at)return 0;
    *at+=n; return 1;
}
static int body_offset(const unsigned char* shell, DWORD size, DWORD* at)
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
static int block(HANDLE output,HCRYPTHASH hash,const unsigned char* data,DWORD size)
{
    return write_all(output,&size,4) && write_all(output,data,size) && CryptHashData(hash,data,size,0);
}
static int compress_body(HANDLE input,HANDLE output,int level,uint64_t expected,unsigned version,char md5[32])
{
    unsigned char in[65536],out[65536];
    HCRYPTHASH hash=0;
    ZStream stream;
    DWORD n, used;
    TransportInput transport;
    int initialized=0, ok=0, result;
    memset(&stream,0,sizeof(stream));
    transport_init(&transport,input,expected,version);
    if(!CryptCreateHash(provider,CALG_MD5,0,0,&hash))goto done;
    if(zinit(&stream,level,zversion(),sizeof(stream))!=0)goto done;
    initialized=1; stream.next_out=out; stream.avail_out=sizeof(out);
    for(;;){
        if(!transport_chunk(&transport,in,sizeof(in),&n))goto done;
        if(!n)break;
        stream.next_in=in; stream.avail_in=n;
        while(stream.avail_in){
            if(zdeflate(&stream,0)!=0)goto done;
            if(!stream.avail_out){
                if(!block(output,hash,out,sizeof(out)))goto done;
                stream.next_out=out;stream.avail_out=sizeof(out);
            }
        }
    }
    if(transport.failed || transport.left)goto done;
    /* BtS ends its native stream with Z_SYNC_FLUSH, not Z_FINISH. */
    for(;;){
        result=zdeflate(&stream,2);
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
    if(initialized){result=zend(&stream);if(result!=0&&result!=-3)ok=0;}
    if(hash)CryptDestroyHash(hash);
    transport_close(&transport);
    return ok;
}

static int numeric_autosave(const WCHAR* name)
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
static void prune(const WCHAR* output,DWORD keep)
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

static int process(const WCHAR* job_path)
{
    JobHeader h;
    HANDLE request=INVALID_HANDLE_VALUE,input=INVALID_HANDLE_VALUE,output=INVALID_HANDLE_VALUE;
    WCHAR target[MAX_PATH_CHARS],raw[MAX_PATH_CHARS],temp[MAX_PATH_CHARS],prefix[MAX_PATH_CHARS];
    unsigned char *shell=NULL,*rollup=NULL;
    DWORD body,zero=0,tail;
    LARGE_INTEGER size;
    char hash[32];
    int ok=0,temp_created=0;
    wcscpy(prefix,job_path);prefix[wcslen(prefix)-4]=0;
    request=CreateFileW(job_path,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(request==INVALID_HANDLE_VALUE||!read_all(request,&h,sizeof(h)))goto done;
    if(h.magic!=JOB_MAGIC||(h.version!=JOB_VERSION && h.version!=JOB_VERSION_RAW)||h.level<-1||h.level>9||!h.rawBytes||
        h.pathChars<2||h.pathChars>MAX_PATH_CHARS||h.shellBytes<44||h.shellBytes>MAX_SHELL||
        h.checksumBytes<76||h.checksumBytes>MAX_CHECKSUM)goto done;
    shell=HeapAlloc(GetProcessHeap(),0,h.shellBytes);rollup=HeapAlloc(GetProcessHeap(),0,h.checksumBytes);
    if(!shell||!rollup||!read_all(request,target,h.pathChars*sizeof(WCHAR))||target[h.pathChars-1]||
        !read_all(request,shell,h.shellBytes)||!read_all(request,rollup,h.checksumBytes))goto done;
    if(!body_offset(shell,h.shellBytes,&body)||h.shellBytes<36||integer(shell+h.shellBytes-36)!=32||
        memcmp(rollup+h.checksumBytes-4,"\x4d\xe6\x40\xbb",4)||
        integer(rollup+h.checksumBytes-76)!=32||integer(rollup+h.checksumBytes-40)!=32||
        !digest(rollup,h.checksumBytes,hash)||memcmp(hash,shell+h.shellBytes-32,32)||
        !digest(marker,sizeof(marker),hash)||memcmp(hash,rollup+h.checksumBytes-72,32))goto done;
    tail=body+4+sizeof(marker);
    if(!add_suffix(raw,prefix,L".raw")||!add_suffix(temp,target,L".c2c-pending"))goto done;
    input=CreateFileW(raw,GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_FLAG_SEQUENTIAL_SCAN,NULL);
    if(input==INVALID_HANDLE_VALUE||!GetFileSizeEx(input,&size)||(uint64_t)size.QuadPart!=h.rawBytes)goto done;
    output=CreateFileW(temp,GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(output==INVALID_HANDLE_VALUE)goto done;
    temp_created=1;
    if(!write_all(output,shell,body)||!compress_body(input,output,h.level,h.rawBytes,h.version,hash))goto done;
    memcpy(rollup+h.checksumBytes-72,hash,32);
    if(!digest(rollup,h.checksumBytes,hash))goto done;
    memcpy(shell+h.shellBytes-32,hash,32);
    if(!write_all(output,&zero,4)||!write_all(output,shell+tail+4,h.shellBytes-tail-4)||!FlushFileBuffers(output))goto done;
    CloseHandle(output);output=INVALID_HANDLE_VALUE;
    if(!MoveFileExW(temp,target,MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))goto done;
    ok=1;prune(target,h.keep);
done:
    if(request!=INVALID_HANDLE_VALUE)CloseHandle(request);
    if(input!=INVALID_HANDLE_VALUE)CloseHandle(input);
    if(output!=INVALID_HANDLE_VALUE)CloseHandle(output);
    if(shell)HeapFree(GetProcessHeap(),0,shell);
    if(rollup)HeapFree(GetProcessHeap(),0,rollup);
    if(!ok&&temp_created)DeleteFileW(temp);
    if(ok)DeleteFileW(raw);
    return ok;
}

static int signal_file(const WCHAR* session,const WCHAR* name)
{
    WCHAR path[MAX_PATH_CHARS],temp[MAX_PATH_CHARS];HANDLE f;
    if(!add_suffix(path,session,name)||!add_suffix(temp,path,L".tmp"))return 0;
    f=CreateFileW(temp,GENERIC_WRITE,FILE_SHARE_READ,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(f==INVALID_HANDLE_VALUE)return 0;
    {const uint32_t version=JOB_VERSION;int ok=write_all(f,&version,4);CloseHandle(f);
     return ok && MoveFileExW(temp,path,MOVEFILE_WRITE_THROUGH);}
}
static int next_job(const WCHAR* session,WCHAR* path)
{
    WCHAR pattern[MAX_PATH_CHARS],name[MAX_PATH_CHARS];
    WIN32_FIND_DATAW entry;HANDLE find;
    if(!add_suffix(pattern,session,L"\\*.job"))return 0;
    find=FindFirstFileW(pattern,&entry);if(find==INVALID_HANDLE_VALUE)return 0;
    name[0]=0;
    do{
        if(!(entry.dwFileAttributes&FILE_ATTRIBUTE_DIRECTORY)&&(!name[0]||wcscmp(entry.cFileName,name)<0))wcscpy(name,entry.cFileName);
    }while(FindNextFileW(find,&entry));
    FindClose(find);
    if(!name[0]||!add_suffix(path,session,L"\\")||wcslen(path)+wcslen(name)>=MAX_PATH_CHARS)return 0;
    wcscat(path,name);return 1;
}

void __cdecl worker_entry(void)
{
    int argc,exit_code=1;
    WCHAR** argv=CommandLineToArgvW(GetCommandLineW(),&argc);
    WCHAR job[MAX_PATH_CHARS],done[MAX_PATH_CHARS];
    HANDLE parent=NULL;HMODULE codec=NULL;
    if(!argv||argc!=4)goto done;
    parent=OpenProcess(SYNCHRONIZE,FALSE,wcstoul(argv[2],NULL,10));
    codec=LoadLibraryW(argv[3]);
    if(!parent||!codec)goto done;
    zinit=(ZInit)GetProcAddress(codec,"deflateInit_");
    zdeflate=(ZDeflate)GetProcAddress(codec,"deflate");
    zend=(ZEnd)GetProcAddress(codec,"deflateEnd");
    zversion=(void*)GetProcAddress(codec,"zlibVersion");
    if(!zinit||!zdeflate||!zend||!zversion||
        !CryptAcquireContextW(&provider,NULL,NULL,PROV_RSA_FULL,CRYPT_VERIFYCONTEXT)||
        !signal_file(argv[1],L"\\ready"))goto done;
    exit_code=0;
    for(;;){
        if(next_job(argv[1],job)){
            if(!process(job)){
                wcscpy(done,job);wcscpy(done+wcslen(done)-4,L".failed");
                MoveFileExW(job,done,MOVEFILE_WRITE_THROUGH);exit_code=2;
            }else DeleteFileW(job);
        }else{
            if(WaitForSingleObject(parent,0)==WAIT_OBJECT_0)break;
            Sleep(10);
        }
    }
done:
    if(provider)CryptReleaseContext(provider,0);
    if(parent)CloseHandle(parent);
    if(codec)FreeLibrary(codec);
    if(argv)LocalFree(argv);
    ExitProcess(exit_code);
}
