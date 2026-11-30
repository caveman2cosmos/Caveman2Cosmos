/* Exercise the production encoder with a synthetic native compressed stream.
   No Python/game initialization or executable patch is performed. */
#include "../Tools/BackgroundAutoSave/Bridge.c"
#include <shellapi.h>

void __cdecl fixture_entry(void)
{
    int argc;
    WCHAR** argv=CommandLineToArgvW(GetCommandLineW(),&argc);
    unsigned char *native,*prefix_data,output[128];
    HANDLE stats_file;
    const int ids[C2C_COMBAT_FIELDS]={7,11,19,31,41,53,67};
    C2CUnitCombatEntry entries[3];
    uint64_t stats[5];
    DWORD i;
    if(!argv||argc!=3)ExitProcess(10);
    native=HeapAlloc(GetProcessHeap(),HEAP_ZERO_MEMORY,136+sizeof(ZStream));
    prefix_data=HeapAlloc(GetProcessHeap(),0,BUFFER_BYTES+17);
    buffer=HeapAlloc(GetProcessHeap(),0,BUFFER_BYTES);
    if(!native||!prefix_data||!buffer)ExitProcess(11);
    for(i=0;i<BUFFER_BYTES+17;++i)prefix_data[i]=(unsigned char)(i%251);
    raw_file=CreateFileW(argv[1],GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(raw_file==INVALID_HANDLE_VALUE)ExitProcess(12);
    owner=GetCurrentThreadId();compact_enabled=1;streams=1;literal_at=0xffffffff;
    captured_stream=(ZStream*)(native+136);captured_stream->next_out=output;captured_stream->avail_out=sizeof(output);
    captured_stream->next_in=prefix_data;captured_stream->avail_in=BUFFER_BYTES+17;
    if(stream_deflate(captured_stream,0)!=0 || !c2c_unit_combat(native,0,NULL,NULL,0))ExitProcess(13);
    memset(entries,0,sizeof(entries));
    entries[0].combat=2999;entries[0].mask=1;entries[0].values[0]=-2147483647-1;
    entries[1].combat=1024;entries[1].mask=64;entries[1].values[6]=2147483647;
    entries[2].combat=0;entries[2].mask=127;
    for(i=0;i<C2C_COMBAT_FIELDS;++i)entries[2].values[i]=(int)i-3;
    if(!c2c_unit_combat(native,3000,ids,entries,3))ExitProcess(14);
    captured_stream->next_in=(const unsigned char*)"between";captured_stream->avail_in=7;
    if(stream_deflate(captured_stream,0)!=0 || !c2c_unit_combat(native,3000,ids,NULL,0))ExitProcess(15);
    captured_stream->next_in=(const unsigned char*)"NATIVE-TAIL";captured_stream->avail_in=11;
    if(stream_deflate(captured_stream,2)!=0 || end_deflate(captured_stream)!=0)ExitProcess(16);
    if(captured_stream->total_in!=raw_bytes || compact_blocks!=2 || override_rows!=3 || default_rows!=5997)ExitProcess(17);
    stats[0]=raw_bytes;stats[1]=transport_bytes;stats[2]=compact_blocks;stats[3]=default_rows;stats[4]=override_rows;
    CloseHandle(raw_file);raw_file=INVALID_HANDLE_VALUE;
    stats_file=CreateFileW(argv[2],GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    if(stats_file==INVALID_HANDLE_VALUE||!write_all(stats_file,stats,sizeof(stats)))ExitProcess(18);
    CloseHandle(stats_file);
    // An I/O failure must consume/discard input so native Write cannot spin.
    failed=1;captured_stream->next_in=(const unsigned char*)"FAIL";captured_stream->avail_in=4;
    if(stream_deflate(captured_stream,0)!=-2 || captured_stream->avail_in)ExitProcess(19);
    ExitProcess(0);
}
