"""Compile the exact HDR6 probe with fake provider nodes and boot arguments. No kernel calls."""
import pathlib, tempfile, subprocess as sp, plistlib
root=pathlib.Path(__file__).resolve().parents[1]
fb=root/'kexts/NVRMFB/fb'
s=(fb/'nvrm-fb.cpp').read_text()
profiles=plistlib.loads((fb/'Info.plist').read_bytes())['IOKitPersonalities']
assert 'NVRMFBHDR6' in profiles, 'no alternative HDR6 matching personality'
base=profiles['NVRMFB']
assert base['IOClass']=='NVRMNVDAFramebuffer' and base['IOProbeScore']==1000
assert profiles['NVRMFBHDR6']==dict(base,IOClass='NVRMAMDCompatFramebuffer',IOProbeScore=1100,IOPropertyMatch={'fb-index':0})
sub='NVRMAMDCompatFramebuffer'
assert 'class '+sub+' : public NVRMNVDAFramebuffer' in s
assert 'OSDefineMetaClassAndStructors('+sub+', NVRMNVDAFramebuffer)' in s
block=s[s.index('static bool hdr6PCIValue('):s.index('// End HDR6 probe')]
assert all(w not in block for w in ['IOService::start','->setProperty(', 'new ', '->attach(', '->detach('])
src=r"""
#include <cstdint>
#include <cassert>
#include <map>
#include <cstring>
#include <string>
#include <cstdio>
using SInt32=int32_t;using UInt32=uint32_t;using UInt8=uint8_t;
struct Obj { virtual ~Obj()=default; };
struct OSData: Obj {
    uint32_t d;unsigned n=4;bool empty=false;
    OSData(uint32_t val):d(val){}
    unsigned getLength()const{return n;}
    const void *getBytesNoCopy()const{return empty?nullptr:&d;}
};
struct OSNumber: Obj { unsigned long long d=0; auto unsigned64BitValue()const{return d;} };
#define OSDynamicCast(T,ptr) dynamic_cast<T*>(ptr)
struct IOService: Obj {
    std::string kind; IOService* parent=nullptr; std::map<std::string,Obj*> props;
    bool metaCast(const char* name){return kind==name;}
    IOService* getProvider(){return parent;}
    Obj* getProperty(const char* name){auto it=props.find(name);return it==props.end()?nullptr:it->second;}
};
static bool off=false,superOK=true;static int calls=0;
static bool nvrm_driver_off(){return off;}
static std::map<std::string,UInt32> args;
static bool PE_parse_boot_argn(const char *k,void* out,int len){
    assert(len==4);auto it=args.find(k);if(it==args.end())return false;
    memcpy(out,&it->second,4);return true;
}
struct NVRMNVDAFramebuffer: IOService {
    IOService* probe(IOService*,SInt32*){calls++;return superOK?this:nullptr;}
};
struct NVRMAMDCompatFramebuffer: NVRMNVDAFramebuffer {IOService* probe(IOService*,SInt32*);};
"""
src+=block
src+=r"""
int main(){
    IOService pci,rm,nub;NVRMAMDCompatFramebuffer fb;SInt32 score=1100;
    pci.kind="IOPCIDevice";rm.kind="NVRM";nub.kind="NVRMDisplay";
    rm.parent=&pci;nub.parent=&rm;
    OSData ven(0x10de),dev(0x2484),sven(0x7377),sd(0x120b);
    OSNumber ix;nub.props["fb-index"]=&ix;
    pci.props={{"vendor-id",&ven},{"device-id",&dev},{"subsystem-vendor-id",&sven},{"subsystem-id",&sd}};
    auto match=[&](){calls=0;auto *p=fb.probe(&nub,&score);assert(score==1100&&calls<=1);return p==&fb;};
    assert(!match());
    args={{"nvfb",1},{"nvfbhdr",1},{"nvfb10bit",1},{"nvfb30bitexp",1}};
    assert(match()&&calls==1);
    assert(!fb.probe(nullptr,&score));
    for(auto key:{"nvfb","nvfbhdr","nvfb10bit","nvfb30bitexp"}){
        args.erase(key);assert(!match());args[key]=0;assert(!match());args[key]=2;assert(!match());args[key]=1;
    }
    for(auto key:{"nvfbsurround","nvfbigpu","nvfbbpc","nvfbformat","nvfbrange"}){
        args[key]=1;assert(!match());args.erase(key);
    }
    args["nvfb6compat"]=0;assert(!match());args["nvfb6compat"]=1;assert(match());
    args["nvfb6compat"]=2;assert(!match());args.erase("nvfb6compat");
    off=true;assert(!match());off=false;superOK=false;assert(!match());superOK=true;
    for(auto p:{&nub,&rm,&pci}){
        auto k=p->kind;p->kind="other";assert(!match());p->kind=k;
    }
    for(auto p:{&nub,&rm}){auto q=p->parent;p->parent=nullptr;assert(!match());p->parent=q;}
    ix.d=1;assert(!match());ix.d=1ull<<32;assert(!match());ix.d=0;
    nub.props.clear();assert(!match());nub.props["fb-index"]=&dev;assert(!match());nub.props["fb-index"]=&ix;
    for(auto &entry:pci.props){
        auto *obj=dynamic_cast<OSData*>(entry.second);entry.second=nullptr;assert(!match());
        entry.second=&ix;assert(!match());entry.second=obj;
        obj->n=2;assert(!match());obj->n=4;obj->d^=1;assert(!match());obj->d^=1;
        obj->empty=true;assert(!match());obj->empty=false;
    }
    assert(match());
    puts("PASS HDR6 primary probe, subsystem, boot flag gates, opt-out, provider types, invalid PCI data, parent failure");
}
"""
with tempfile.TemporaryDirectory() as d:
    srcfile=pathlib.Path(d)/'hdr6.cpp';srcfile.write_text(src);exe=srcfile.with_suffix('')
    sp.run(['xcrun','clang++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',str(srcfile),'-o',str(exe)],check=True)
    sp.run([str(exe)],check=True)
