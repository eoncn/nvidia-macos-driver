"""Replay IOFramebuffer connection depth getters with the host SDK and production code."""
import pathlib,subprocess,tempfile,sys
root=pathlib.Path(__file__).resolve().parents[1]
fb=root/'kexts/NVRMFB/fb'
source=(fb/'nvrm-fb.cpp').read_text()
def method(s):
    a=source.index(s)
    return source[a:source.index('\n}',a)+2]+'\n'
fixture=r'''
#include <cassert>
#include <cstdlib>
#include <cstdint>
#include <initializer_list>
#include <cstdio>
#include <cstring>
#include <IOKit/graphics/IOGraphicsTypes.h>
#define detailedTimingModeID __reservedA[0]
#include "nvrm-fb-safety.h"
#include "nvrmfb_hdr30.h"
#define FBSEL(a)
#define FBLOGV(...) ((void)0)
#define FBLOG(...) ((void)0)
static bool gExp30=true,gTenBit=true,gHdrOn=true;
static int gNDpy=1,gColorFormat=3,gColorBpc=0;
static constexpr unsigned kNvrmColorFormatAuto=3;
static unsigned gSurroundMaskOrig=0;
static struct {unsigned hdaConnectorType;bool mst;} gDpy[1]={{0x400,false}};
using SInt64=long long;
static inline void OSAddAtomic64(SInt64 n, SInt64* p){*p+=n;}
struct Framebuffer {
    IOReturn getAttributeForConnection(IOIndex,IOSelect,uintptr_t*){return kIOReturnUnsupported;}
};
struct NVRMNVDAFramebuffer: Framebuffer {
    using super=Framebuffer;
    unsigned fIndex=0, fEdidSize=256, fTransform=0;
    unsigned char fEdid[256]={};
    bool fDpyLost=false,fHidden=false,fInternal=false,fProxy=false,fHdrCapable=true;
    bool fHdrActive=false, fScan30=false, fHeadSlept=false, fModeSet=false;
    IODetailedTimingInformationV2 fCurDT{};
    bool experimental30() const;
    IOReturn getAttributeForConnection(IOIndex,IOSelect,uintptr_t*);
    uintptr_t hdr5Depth(IOIndex, IOSelect) const;
};
'''
fixture+=source[source.index('struct NVRMHdr5Stats {'):source.index('static NVRMHdr5Stats gHdr5Stats;')]
fixture+='static NVRMHdr5Stats gHdr5Stats;\n'
code=method('bool NVRMNVDAFramebuffer::experimental30(')
code+=method('uintptr_t NVRMNVDAFramebuffer::hdr5Depth(')
code+=method('IOReturn NVRMNVDAFramebuffer::getAttributeForConnection(')
checks=r'''
static void checksum(unsigned char *e){
    unsigned sum=0;for(int i=0;i<127;i++)sum+=e[i];e[127]=(unsigned char)(0-sum);
}
int main(int argc,char**argv){
    using FB=NVRMNVDAFramebuffer;
    FB f;
    unsigned char *e=f.fEdid;
    const unsigned char edidHead[]={0,255,255,255,255,255,255,0,0x25,0xe3,0,0};
    memcpy(e,edidHead,sizeof(edidHead));
    e[18]=1;e[19]=4;e[20]=0xb5;e[126]=1;e[57]=0xfc;memcpy(e+59,"27M2U-D\n     ",13);
    const unsigned char ext[]={2,3,8,0,0xe3,6,4,1};
    memcpy(e+128,ext,sizeof(ext));checksum(e);checksum(e+128);
    if(argc==2) {
        auto input=fopen(argv[1],"rb");assert(input && fread(e,1,256,input)==256);fclose(input);
    }
    assert(nvrmEdidValid(e,256) && nvrmEdidHdrPq(e,256,nullptr));
    auto get=[&](IOSelect a, IOIndex idx=0) {
        uintptr_t v=0;
        assert(f.getAttributeForConnection(idx,a,&v)==kIOReturnSuccess);
        return v;
    };
    constexpr unsigned rgb8=kIODisplayRGBColorComponentBits8,rgb10=kIODisplayRGBColorComponentBits10;
    auto check=[&](unsigned supported,unsigned current){
        auto d=get(kConnectionColorDepthsSupported);
        auto c=get(kConnectionControllerDepthsSupported);
        auto a=get(kConnectionControllerColorDepth);
        if(d!=supported||c!=supported||a!=current) {
            fprintf(stderr,"FAIL expected display/controller/current=%x/%x/%x, actual=%lx/%lx/%lx\n",supported,supported,current,d,c,a);
            exit(1);
        }
    };
    check(rgb8|rgb10,rgb8);
    puts("PASS: RGB8+10 capability before mode selection, RGB8 initial controller");
    auto &t=f.fCurDT;
    t.detailedTimingModeID=0x50000;
    t.horizontalActive=3840;t.verticalActive=2160;t.horizontalBlanking=560;t.verticalBlanking=90;
    t.pixelClock=594000000;t.pixelEncoding=kIOPixelEncodingRGB444;t.bitsPerColorComponent=kIOBitsPerColorComponent10;
    t.colorimetry=kIOColorimetryBT2100;t.dynamicRange=kIODynamicRangeHDR10;
    f.fScan30=true; f.fModeSet=true;
    check(rgb8|rgb10,rgb8);
    f.fHdrActive=true;
    check(rgb8|rgb10,rgb10);
    puts("PASS: accepted 4K60 HDR controller selection differs from capabilities");
    if(gHdr5Stats.queries!=9 || gHdr5Stats.display10!=3 || gHdr5Stats.controller10!=3 || gHdr5Stats.current10!=1){
        fprintf(stderr,"FAIL: 9 actual controller/display queries expected, saw %lld\n",gHdr5Stats.queries);return 1;
    }
    gHdr5Stats.recordFlip(false,true,true,true);
    gHdr5Stats.recordFlip(true,false,true,true);
    gHdr5Stats.recordFlip(true,true,false,false);
    assert(!gHdr5Stats.direct8 && !gHdr5Stats.home30);
    gHdr5Stats.recordFlip(true,true,true,true);
    gHdr5Stats.recordFlip(true,true,false,true);
    assert(gHdr5Stats.direct8==1 && gHdr5Stats.home30==1);
    puts("PASS: controller reads, accepted direct 8-bit HDR flips and 30-bit returns counted separately");
    for(bool *flag : {&f.fModeSet,&f.fHdrActive,&f.fScan30,&f.fHeadSlept}) {
        *flag=!*flag;check(rgb8|rgb10,rgb8);*flag=!*flag;
    }
    t.dynamicRange=kIODynamicRangeSDR;check(rgb8|rgb10,rgb8);t.dynamicRange=kIODynamicRangeHDR10;
    t.pixelClock=297000000;check(rgb8|rgb10,rgb8);t.pixelClock=594000000;
    for(bool *flag : {&gExp30,&gTenBit,&gHdrOn,&f.fHdrCapable,&f.fProxy,&f.fInternal,&f.fDpyLost,&f.fHidden,&gDpy[0].mst}) {
        *flag=!*flag;check(rgb8,rgb8);*flag=!*flag;
    }
    f.fTransform=1;check(rgb8,rgb8);f.fTransform=0;
    f.fIndex=1;check(rgb8,rgb8);f.fIndex=0;
    gSurroundMaskOrig=3;check(rgb8,rgb8);gSurroundMaskOrig=0;
    gNDpy=2;check(rgb8,rgb8);gNDpy=1;
    gDpy[0].hdaConnectorType=0x800;check(rgb8,rgb8);gDpy[0].hdaConnectorType=0x400;
    for(int b:{6,8,12}) {gColorBpc=b;check(rgb8,rgb8);}
    gColorBpc=10;gColorFormat=0;check(rgb8|rgb10,rgb10);
    gColorFormat=1;check(rgb8,rgb8);gColorFormat=2;check(rgb8,rgb8);
    gColorFormat=3;gColorBpc=0;
    assert(get(kConnectionColorDepthsSupported,1)==rgb8);
    assert(f.getAttributeForConnection(0,kConnectionColorDepthsSupported,nullptr)==kIOReturnSuccess);
    assert(get(kConnectionColorModesSupported)==0x1);
    for (unsigned size:{0,127,128,255,257}) { f.fEdidSize=size;check(rgb8,rgb8); }
    f.fEdidSize=256;
    const FB good=f;
    for (unsigned i:{8,10,18,19,20}) {
        e[i]^=0x10;checksum(e);check(rgb8,rgb8); f=good;
    }
    // Valid checksums on a different model, then a damaged EDID and no PQ.
    for (unsigned i=54;i<=108;i+=18) if(e[i+3]==0xfc) e[i+5]='X';
    checksum(e);check(rgb8,rgb8);f=good;
    e[255]^=1;check(rgb8,rgb8);f=good;
    memset(e+128,0,128);e[128]=2;e[129]=3;e[130]=4;checksum(e+128);check(rgb8,rgb8);f=good;
    check(rgb8|rgb10,rgb10);
    puts("PASS: SDR, sleep, 30 Hz, user overrides, non-target EDIDs, no PQ, hotplug, rotation, multi-head and opt-out");
}
'''
with tempfile.TemporaryDirectory() as d:
    src=pathlib.Path(d)/'depth.cpp';src.write_text(fixture+code+checks)
    exe=str(src.with_suffix(''))
    subprocess.run(['xcrun','clang++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-I',str(fb),str(src),'-o',exe],check=True)
    sys.exit(subprocess.run([exe,*sys.argv[1:]]).returncode)
