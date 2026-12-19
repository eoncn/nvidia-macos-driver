// clang++ -std=c++17 -Ikexts/NVRMFB/fb tools/test_hdr2_probe.cpp -o /tmp/hdr2 && /tmp/hdr2
// Test the non-committing probes at the modeset interface.
#include <cassert>
#include <cstdio>
#include <cstring>
enum { NV_FALSE=0, NVKMS_KAPI_LAYER_PRIMARY_IDX=0, NVKMS_OUTPUT_COLORIMETRY_DEFAULT=0 };
struct Surface { int bits; };
struct Head {
    struct {
        bool bActive=true;
        unsigned numDisplays=1;
        struct { bool enabled=true; int eotf=2; } hdrInfoFrame;
        unsigned colorBpc=10, colorimetry=3;
        bool postcompColorPassthrough=true;
    } modeSetConfig;
    struct { struct {Surface* surface;} config; } layerRequestedConfig[1];
};
struct Config { Head headRequestedConfig[2]; };
struct Reply { int flipResult; };
struct Kms {
    unsigned calls=0;
    bool applyModeSetConfig(int device, const Config *c, Reply *reply, int commit) {
        assert(device==7 && !commit && reply->flipResult==0);
        const auto &h=c->headRequestedConfig[1];
        const auto &m=h.modeSetConfig;
        auto *p=h.layerRequestedConfig[0].config.surface;
        assert(c->headRequestedConfig[0].modeSetConfig.colorBpc==10);
        assert(p && m.bActive && m.numDisplays==1);
        if (m.hdrInfoFrame.enabled) {
            assert(m.colorimetry==3 && m.postcompColorPassthrough && m.hdrInfoFrame.eotf==2);
            assert(p->bits==30 && !m.colorBpc);
        } else {
            assert(!m.colorimetry && !m.postcompColorPassthrough);
            assert((p->bits==8 && m.colorBpc==8) || (p->bits==30 && (m.colorBpc==0 || m.colorBpc==10)));
        }
        ++calls;
        reply->flipResult=123;
        return m.colorBpc!=10;
    }
};
#include "nvrmfb_hdr2_probe.h"
int main(){
    Config cfg; Reply rep{}; Kms kms;
    Surface s8{8},s30{30};
    auto &h=cfg.headRequestedConfig[1];
    h.layerRequestedConfig[0].config.surface=&s30;
    Config before=cfg;
    auto test=[&](bool eligible, Surface *src) {
        return nvrmHdr2Probes(eligible,&kms,7,&cfg,&rep,1,src);
    };
    assert(test(false,&s8)==0 && kms.calls==0);
    assert(test(true,&s8)==0x0f0b && kms.calls==4);
    assert(!memcmp(&before,&cfg,sizeof cfg));
    assert(test(true,nullptr)==0x0e0a && kms.calls==7);
    assert(!memcmp(&before,&cfg,sizeof cfg));
    h.modeSetConfig.hdrInfoFrame.enabled=false;
    assert(!test(true,&s8));h.modeSetConfig.hdrInfoFrame.enabled=true;
    h.modeSetConfig.numDisplays=2;
    assert(!test(true,&s8));h.modeSetConfig.numDisplays=1;
    h.modeSetConfig.bActive=false;
    assert(!test(true,&s8) && kms.calls==7);
    puts("PASS: test-only A/B/C/E, no commit, preserve caller config, skip unavailable 8-bit surface, disabled and multi-display guards");
}
