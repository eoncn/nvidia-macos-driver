"""Exercise the actual pixel and display-mode callbacks on macOS with a host-side modeset boundary."""
import pathlib, subprocess, sys, tempfile
root = pathlib.Path(__file__).resolve().parents[1]
fb = root/'kexts/NVRMFB/fb'
src = (fb/'nvrm-fb.cpp').read_text()
def method(name, ret="IOReturn"):
    a = src.index(ret+' NVRMNVDAFramebuffer::'+name+'(')
    return src[a:src.index('\n}',a)+2]+'\n'
fixture = r'''
#include <cassert>
#include <initializer_list>
#include <cstdio>
#include <cstring>
#include <IOKit/graphics/IOGraphicsTypes.h>
#define detailedTimingModeID __reservedA[0]
#define FBLOGV(...) ((void)0)
#define FBLOG(...) ((void)0)
using NvU32=UInt32;
#define nvu_zero(p,n) memset(p,0,n)
static bool gHdrOn=true, gTenBit=true, gExp30=true;
static unsigned gSurroundMaskOrig=0;
#include "nvrmfb_hdr30.h"
#include "nvrm-fb-safety.h"
struct NvKmsKapiDisplayMode { struct { UInt32 refreshRate=60000; } timings; };
struct NVRMBoundedGate { NVRMBoundedGate(int){} bool held(){return true;} };
constexpr int kModeChangeGateMs=100;
bool OSCompareAndSwap(UInt32 a, UInt32 b, UInt32 *v){if (*v!=a) return false; *v=b;return true;}
struct NVRMNVDAFramebuffer {
    UInt32 fNewIdOnce=0, fSurN=0, calls=0;
    IOIndex fDesktopDepth=0;
    IODisplayModeID fCurId=0x10000;
    bool fPendingScaled=false, fHdrWant=false, fModeSet=true, fail=false;
    UInt64 fPendingLoad=0;
    NvKmsKapiDisplayMode fBootMode, fMode;
    IODetailedTimingInformationV2 fCurDT{};
    IOReturn setDisplayMode(IODisplayModeID, IOIndex);
    IOReturn getCurrentDisplayMode(IODisplayModeID*, IOIndex*);
    IOReturn getInformationForDisplayMode(IODisplayModeID, IODisplayModeInformation*);
    void dtSurfaceSize(const IODetailedTimingInformationV2*, NvU32*, NvU32*);
    bool dtIsCurrent(const IODetailedTimingInformationV2 &d) { return d.detailedTimingModeID==(UInt32)fCurId; }
    bool edidModeFor(const IODetailedTimingInformationV2 *,NvKmsKapiDisplayMode*){return true;}
    void dtToKapi(const IODetailedTimingInformationV2 *,NvKmsKapiDisplayMode*){}
    bool fCurHaveImage=true;
    unsigned repacked=0;
    bool cursorPack(){++repacked; return true;}
    void refreshDisplayAudioProperties(){}
    IOReturn switchSurround(IODisplayModeID){return kIOReturnUnsupportedMode;}
    bool applyMode(){return true;}
    IOReturn switchMode(IODisplayModeID id,const NvKmsKapiDisplayMode&,NvU32,NvU32,UInt32,IOIndex depth=0){
        ++calls;
        if(fail) return kIOReturnNoMemory;
        fCurId=id;return kIOReturnSuccess;
    }
    bool fProxy=false, fInternal=false, fHdrCapable=true;
    unsigned fNDT=1, fBootW=3840,fBootH=2160,fBootPitch=15360,fW=3840,fH=2160,fPitch=15360;
    unsigned fPxPitch=4096,fPxW=1024,fPxH=768,fPitchAlign=256, fTransform=0;
    unsigned fEdidMmW=600,fEdidMmH=340;
    IODetailedTimingInformationV2 fDT[512]={};
    unsigned addKmsRefreshModes(unsigned n) {
        auto &d=fDT[n++];d={};d.detailedTimingModeID=0x10000;
        d.horizontalActive=3840;d.verticalActive=2160;d.horizontalBlanking=560;d.verticalBlanking=90;d.pixelClock=594000000;
        return n;
    }
    bool listBootMode() const {return true;}
    unsigned getDisplayModeCount();
    unsigned addHdr30Modes(unsigned n);
    unsigned fIndex=0, publishedDepth=99, publishedBpc=0, publishedMode=0;
    bool fHdrActive=false, fScan30=false;
    void setProperty(const char *name, unsigned long long v,unsigned){
        if(!strcmp(name,"NVRMHDR4DesktopBpc")) publishedBpc=v;
        if(!strcmp(name,"NVRMHDR4Mode")) publishedMode=v;
        if(!strcmp(name,"NVRMExpDesktopDepth")) publishedDepth=v;
    }
    static constexpr IODisplayModeID kModeId=1;
    IOReturn getPixelInformation(IODisplayModeID, IOIndex, IOPixelAperture, IOPixelInformation*);
    int dtIndex(IODisplayModeID) const;
    bool experimental30() const;
    IOIndex maxDesktopDepth(const IODetailedTimingInformationV2 &d) const;
    bool primary10(const IODetailedTimingInformationV2 &d) const;
    bool offers30(const IODetailedTimingInformationV2 &d) const;
};
'''
funcs=method('dtIndex','int')+method('getPixelInformation')
funcs+=method('maxDesktopDepth','IOIndex')
for f in ('experimental30','offers30','primary10'):
    funcs+=method(f,"bool")
a=src.index('static void dtRasterTurned(',src.index('void NVRMNVDAFramebuffer::dtSurfaceSize('))
funcs+=src[a:src.index('\n}',a)+2]+'\n'
funcs+=method('dtSurfaceSize','void')+method('getInformationForDisplayMode')+method('setDisplayMode')+method('getCurrentDisplayMode')
a=src.index('IOItemCount getDisplayModeCount() override {')
funcs+='unsigned NVRMNVDAFramebuffer::getDisplayModeCount() '+src[src.index('{',a):src.index('fNDT; }',a)+7]+'\n'
funcs+=method("addHdr30Modes","unsigned")
checks=r'''
int main(int argc, char **argv) {
    NVRMNVDAFramebuffer f;
    auto &d=f.fDT[0];d.detailedTimingModeID=0x10000;
    d.horizontalActive=3840;d.verticalActive=2160;d.horizontalBlanking=560;d.verticalBlanking=90;d.pixelClock=594000000;
    IOPixelInformation p{};
    auto get=[&](int depth){return f.getPixelInformation(0x10000,depth,kIOFBSystemAperture,&p);};
    gExp30=false;
    assert(get(0)==kIOReturnSuccess && p.bitsPerComponent==8 && p.componentMasks[0]==0xff0000);
    assert(get(1)==kIOReturnUnsupportedMode);
    gExp30=true;
    assert(get(1)==kIOReturnSuccess);
    assert(p.bitsPerComponent==10 && p.bitsPerPixel==32 && p.bytesPerRow==15360);
    assert(p.componentMasks[0]==0x3ff00000 && p.componentMasks[1]==0xffc00 && p.componentMasks[2]==0x3ff);
    assert(!strcmp(p.pixelFormat,kIO30BitDirectPixels));
    assert(get(2)==kIOReturnUnsupportedMode);
    assert(f.getPixelInformation(1,1,kIOFBSystemAperture,&p)==kIOReturnUnsupportedMode);
    f.fHdrCapable=false;assert(get(1)==kIOReturnUnsupportedMode);f.fHdrCapable=true;
    f.fProxy=true;assert(get(1)==kIOReturnUnsupportedMode);f.fProxy=false;
    gTenBit=false;assert(get(1)==kIOReturnUnsupportedMode);gTenBit=true;
    IODisplayModeInformation info{};
    assert(!f.getInformationForDisplayMode(0x10000,&info) && info.maxDepthIndex==1);
    assert(!f.getInformationForDisplayMode(1,&info) && info.maxDepthIndex==0);
    auto current=[&](){IOIndex depth=99; IODisplayModeID id=0;
        assert(!f.getCurrentDisplayMode(&id,&depth) && id==f.fCurId);return depth;};
    assert(f.setDisplayMode(0x10000,1)==kIOReturnSuccess && current()==1 && f.calls==1 && f.repacked==1);
    assert(!f.setDisplayMode(0x10000,1) && f.calls==1);
    const unsigned beforeFailure=f.repacked;
    f.fail=true;
    assert(f.setDisplayMode(0x10000,0)==kIOReturnNoMemory && current()==1 && f.calls==2);
    assert(f.publishedDepth==1 && f.repacked==beforeFailure);
    f.fail=false;
    assert(!f.setDisplayMode(0x10000,0) && current()==0 && f.calls==3);
    assert(f.publishedDepth==0 && f.repacked==beforeFailure+1);
    assert(f.setDisplayMode(1,1)==kIOReturnUnsupportedMode && current()==0);
    assert(f.setDisplayMode(0x10000,2)==kIOReturnUnsupportedMode && f.calls==3);
    gExp30=false;
    assert(f.setDisplayMode(0x10000,1)==kIOReturnUnsupportedMode && f.calls==3);
    assert(!f.getInformationForDisplayMode(0x10000,&info) && info.maxDepthIndex==0);
    gExp30=true;
    f.fCurDT={};f.fNDT=0;
    assert(f.getDisplayModeCount()==3 && f.fNDT==2);
    assert(f.fDT[1].detailedTimingModeID==0x50000 && f.fDT[1].dynamicRange==kIODynamicRangeHDR10);
    // V3 boot trace: macOS selects the HDR timing with depth index zero.
    auto hdrPixel=[&](int depth){return f.getPixelInformation(0x50000,depth,kIOFBSystemAperture,&p);};
    assert(!hdrPixel(0) && p.bitsPerComponent==10 && !strcmp(p.pixelFormat,kIO30BitDirectPixels));
    assert(p.bitsPerPixel==32 && p.bytesPerRow==15360 && p.activeWidth==3840 && p.activeHeight==2160);
    assert(p.componentMasks[0]==0x3ff00000 && p.componentMasks[1]==0xffc00 && p.componentMasks[2]==0x3ff);
    assert(!f.getInformationForDisplayMode(0x50000,&info) && !info.maxDepthIndex && !(info.flags & kDisplayModeDefaultFlag));
    assert(hdrPixel(1)==kIOReturnUnsupportedMode);
    assert(f.setDisplayMode(0x50000,1)==kIOReturnUnsupportedMode && current()==0);
    f.fail=true;
    assert(f.setDisplayMode(0x50000,0)==kIOReturnNoMemory && f.publishedMode==0x10000 && f.publishedBpc==8);
    f.fail=false;
    assert(!f.setDisplayMode(0x50000,0) && current()==0 && f.fHdrWant);
    assert(f.publishedMode==0x50000 && f.publishedBpc==10);
    assert(!get(0) && p.bitsPerComponent==8);
    for (int i=0;i<5;++i) {
        gExp30=i!=0; f.fTransform=(i==1); gSurroundMaskOrig=(i==2); f.fInternal=(i==3); f.fHdrCapable=i!=4;
        assert(!hdrPixel(0) && p.bitsPerComponent==8);
    }
    gExp30=true; f.fTransform=0; gSurroundMaskOrig=0; f.fInternal=false; f.fHdrCapable=true;
    auto &h=f.fDT[1];auto orig=h;
    h.dynamicRange=kIODynamicRangeSDR;assert(!hdrPixel(0) && p.bitsPerComponent==8);h=orig;
    h.pixelClock=296700000;assert(!hdrPixel(0) && p.bitsPerComponent==8);h=orig;
    h.horizontalScaled=1920;assert(!hdrPixel(0) && p.bitsPerComponent==8);h=orig;
    h.bitsPerColorComponent=kIOBitsPerColorComponent8;assert(!hdrPixel(0) && p.bitsPerComponent==8);h=orig;
    puts("PASS: 4K60 HDR depth zero RGB10 only, rejected change, SDR fallback and eligibility");
    f.fNDT=0;assert(f.getDisplayModeCount()==3 && f.dtIndex(0x10000)>=0 && f.dtIndex(0x50000)>=0);
    assert(!f.setDisplayMode(0x10000,0) && !f.fHdrWant && !current());
    assert(f.addHdr30Modes(2)==2);
    f.fDT[1]=d;f.fDT[1].detailedTimingModeID=0x50000;assert(f.addHdr30Modes(2)==2);
    f.fDT[1]={};assert(f.addHdr30Modes(510)==511);
    assert(f.addHdr30Modes(511)==511 && f.addHdr30Modes(512)==512);
    f.fHdrCapable=false;assert(f.addHdr30Modes(1)==1);f.fHdrCapable=true;
    f.fTransform=1;assert(f.addHdr30Modes(1)==1);f.fTransform=0;
    f.fInternal=true;assert(f.addHdr30Modes(1)==1);f.fInternal=false;
    gSurroundMaskOrig=1;assert(f.addHdr30Modes(1)==1);gSurroundMaskOrig=0;
    gHdrOn=false;assert(f.addHdr30Modes(1)==1);gHdrOn=true;
    d.horizontalScaled=1920;assert(f.addHdr30Modes(1)==1);d.horizontalScaled=0;
    d.dscSliceWidth=960;assert(f.addHdr30Modes(1)==1);d.dscSliceWidth=0;
    d.pixelClock=1188000000;assert(f.addHdr30Modes(1)==1);d.pixelClock=594000000;
    d.signalConfig=kIOInterlacedCEATiming;assert(f.addHdr30Modes(1)==1);d.signalConfig=0;
    d.bitsPerColorComponent=kIOBitsPerColorComponent8;assert(f.addHdr30Modes(1)==1);d.bitsPerColorComponent=0;
    d.detailedTimingModeID=0x40000;assert(f.getPixelInformation(0x40000,1,kIOFBSystemAperture,&p)==kIOReturnUnsupportedMode);
    assert(!f.getInformationForDisplayMode(0x40000,&info) && info.maxDepthIndex==0);
    d.detailedTimingModeID=0x20000;assert(f.addHdr30Modes(1)==1);
    puts("PASS: initial enumeration, HDR/SDR roundtrip, duplicate, capacity and ineligible modes");
    if(argc==2){
        FILE *fp=fopen(argv[1],"rb");assert(fp);
        IODetailedTimingInformationV2 original[60];
        assert(fread(original,sizeof(original),1,fp)==1 && getc(fp)==EOF);fclose(fp);
        memcpy(f.fDT,original,sizeof(original));gExp30=false;
        assert(f.addHdr30Modes(60)==60);gExp30=true;
        f.fNDT=f.addHdr30Modes(60);
        assert(f.fNDT==62 && !memcmp(original,f.fDT,sizeof(original)) && f.addHdr30Modes(62)==62);
        for (unsigned id : {0x10000u,0x10600u}) {
            int i=f.dtIndex(id),j=f.dtIndex(id+0x40000);assert(i>=0 && j>=60);
            auto expected=f.fDT[i];expected.detailedTimingModeID=id+0x40000;
            expected.dynamicRange=kIODynamicRangeHDR10;expected.bitsPerColorComponent=kIOBitsPerColorComponent10;
            expected.pixelEncoding=kIOPixelEncodingRGB444;expected.colorimetry=kIOColorimetryBT2100;
            assert(!memcmp(&expected,&f.fDT[j],sizeof(expected)));
            assert(!f.getInformationForDisplayMode(id+0x40000,&info) && info.maxDepthIndex==(id==0x10000 ? 0 : 1));
            assert(!f.getPixelInformation(id+0x40000,0,kIOFBSystemAperture,&p));
            assert(p.bitsPerComponent==(id==0x10000 ? 10 : 8));
            if(id==0x10600) assert(!f.getPixelInformation(0x50600,1,kIOFBSystemAperture,&p) && p.bitsPerComponent==10);
            printf("PASS: 27M2U-D replay 0x%x -> 0x%x 3840x2160 %.3f Hz RGB10 BT.2100 HDR10, originals unchanged\n",
                   id,id+0x40000,info.refreshRate/65536.0);
        }
    }
    puts("PASS: depth-only switch, no-op, rollback on failure, mode capabilities");
    puts("PASS: real getPixelInformation, masks, pitch, default and unsupported depths");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    source=pathlib.Path(tmp)/'host.cpp'
    source.write_text(fixture+funcs+checks)
    binary=pathlib.Path(tmp)/'host'
    subprocess.run(['clang++','-std=c++17','-I'+str(fb), str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary),*sys.argv[1:]],check=True)
