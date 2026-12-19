// A short, non-activating macOS Metal probe. No display changes, screen capture,
// kernel writes or window inspection. Only the app's own pixels are read back.
#import <AppKit/AppKit.h>
#import <QuartzCore/QuartzCore.h>
#import <Metal/Metal.h>
#import <IOSurface/IOSurface.h>
#include <sys/sysctl.h>
#include <stdint.h>
#include <stdatomic.h>
#include <string.h>
#include <time.h>

enum { W = 1024, H = 120, Frames = 32 };
static const char *keys[] = {"ok","fail","src_surf","src_res","flips","async_flips","l10r","half","30bit",
                             "flip_refused","async_refused","async_drop","flip_home","late"};
enum { N = sizeof(keys)/sizeof(*keys) };
typedef struct { int64_t value[N]; } Counts;
static Counts sample(void) {
    Counts c = {0};
    for (int i=0;i<N;i++) {
        char name[100]; snprintf(name,sizeof(name),"debug.nvaccel_iop_%s",keys[i]);
        size_t len=sizeof(c.value[i]);
        if (sysctlbyname(name,&c.value[i],&len,NULL,0)!=0 || len!=sizeof(c.value[i])) {
            fprintf(stderr,"Missing counter %s\n",name); exit(2);
        }
    }
    return c;
}
static int64_t direct8(void) {
    int64_t value=0;
    size_t len=sizeof(value);
    int rc=sysctlbyname("debug.nvrmfb_hdr5_direct8",&value,&len,NULL,0);
    return !rc && len==sizeof(value)?value:-1;
}
static void pump(double seconds) {
    NSDate *end=[NSDate dateWithTimeIntervalSinceNow:seconds];
    while (end.timeIntervalSinceNow>0) {
        NSEvent *event=[NSApp nextEventMatchingMask:NSEventMaskAny untilDate:end
                        inMode:NSDefaultRunLoopMode dequeue:YES];
        if (event) [NSApp sendEvent:event];
    }
}
static void fill(uint8_t *p,MTLPixelFormat f, int n) {
    for (int y=0;y<H;y++) for (int x=0;x<W;x++) {
        unsigned i = y>=H-8 && abs(x-(n*29)%W)<15 ? 0 : x;
        unsigned idx = y*W+x;
        if (f==MTLPixelFormatRGBA16Float) {
            _Float16 *h=(_Float16 *)p+4*idx;
            h[0]=h[1]=h[2]=y>=H-12 && y<H-8 && x>=W-64 ? 1.25f : i/1024.f;
            h[3]=1;
        } else if (f==MTLPixelFormatBGR10A2Unorm) {
            ((uint32_t *)p)[idx]=0xc0000000u | (i<<20) | (i<<10) | i;
        } else {
            ((uint32_t *)p)[idx]=0xff000000u | (i>>2)*0x10101u;
        }
    }
}
static int levels(const uint8_t *p, int bpp) {
    int n=1;
    for(int x=1;x<W;x++) if (memcmp(p+x*bpp,p+(x-1)*bpp,bpp)!=0) n++;
    return n;
}
static atomic_int shown[8];
static int runCase(NSPanel *window, id<MTLDevice> device, id<MTLCommandQueue> q,
                   MTLPixelFormat fmt, BOOL edr, const char *name, int stage) {
    int bpp=fmt==MTLPixelFormatRGBA16Float?8:4;
    int row=W*bpp, bytes=row*H;
    id<MTLBuffer> upload=[device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
    id<MTLBuffer> readback=[device newBufferWithLength:bytes options:MTLResourceStorageModeShared];
    if (!upload.contents || !readback.contents) return 2;
    CAMetalLayer *layer=nil;
    id<MTLTexture> scratch=nil;
    if (window) {
        layer=[CAMetalLayer layer];
        layer.device=device; layer.pixelFormat=fmt;
        layer.framebufferOnly=NO; layer.opaque=YES;
        layer.contentsScale=window.backingScaleFactor;
        layer.drawableSize=CGSizeMake(W,H);
        CGColorSpaceRef cs=CGColorSpaceCreateWithName(fmt==MTLPixelFormatRGBA16Float ?
                                  kCGColorSpaceExtendedLinearSRGB : kCGColorSpaceSRGB);
        layer.colorspace=cs; CGColorSpaceRelease(cs);
        layer.wantsExtendedDynamicRangeContent=edr;
        if (strcmp(name,"FP16_HDR10")==0) {
            layer.EDRMetadata=[CAEDRMetadata HDR10MetadataWithMinLuminance:0.005f
                          maxLuminance:1000.f opticalOutputScale:100.f];
            if (!layer.EDRMetadata) return 2;
        }
        window.contentView.layer=layer;
        window.contentView.wantsLayer=YES;
        [window orderFrontRegardless];
        [CATransaction flush];
        pump(0.1);
    } else {
        MTLTextureDescriptor *d=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:fmt width:W height:H mipmapped:NO];
        d.storageMode=MTLStorageModePrivate;
        scratch=[device newTextureWithDescriptor:d];
    }
    int checks=0, nlevels=0, visible=0, expected=fmt==MTLPixelFormatBGRA8Unorm?256:1024;
    uint32_t fourcc=0;
    double start=CACurrentMediaTime();
    Counts before=sample();
    int64_t before8=direct8();
    const int count=window?Frames:1;
    for(int n=0;n<count;n++) @autoreleasepool {
        id<CAMetalDrawable> dr = window?[layer nextDrawable]:nil;
        id<MTLTexture> tex = window ? dr.texture : scratch;
        if (!tex || tex.pixelFormat!=fmt || tex.width!=W || tex.height!=H) {
            fprintf(stderr,"Unexpected drawable %s format=%lu size=%lux%lu\n",name,
               (unsigned long)tex.pixelFormat,(unsigned long)tex.width,(unsigned long)tex.height); return 2;
        }
        if (n==0 && tex.iosurface) fourcc=IOSurfaceGetPixelFormat(tex.iosurface);
        fill(upload.contents,fmt,n);
        memset(readback.contents,0x5a,bytes);
        id<MTLCommandBuffer> cmd=[q commandBuffer];
        id<MTLBlitCommandEncoder> blit=[cmd blitCommandEncoder];
        MTLSize size=MTLSizeMake(W,H,1);
        MTLOrigin zero=MTLOriginMake(0,0,0);
        [blit copyFromBuffer:upload sourceOffset:0 sourceBytesPerRow:row sourceBytesPerImage:bytes
                 sourceSize:size toTexture:tex destinationSlice:0 destinationLevel:0 destinationOrigin:zero];
        [blit copyFromTexture:tex sourceSlice:0 sourceLevel:0 sourceOrigin:zero sourceSize:size toBuffer:readback
             destinationOffset:0 destinationBytesPerRow:row destinationBytesPerImage:bytes];
        [blit endEncoding];
        if (dr) {
            [dr addPresentedHandler:^(id<MTLDrawable> d) {
                if(d.presentedTime>0) atomic_fetch_add(&shown[stage],1);
            }];
            [cmd presentDrawable:dr];
        }
        [cmd commit]; [cmd waitUntilCompleted];
        if (cmd.status!=MTLCommandBufferStatusCompleted) {
            fprintf(stderr,"Command failed %s %s\n",name,cmd.error.description.UTF8String); return 2;
        }
        nlevels=levels(readback.contents,bpp);
        if(nlevels!=expected || memcmp(upload.contents,readback.contents,bytes)!=0) {
            fprintf(stderr,"Pixel mismatch %s frame %d levels %d\n",name,n,nlevels);return 1;
        }
        checks++;
        if (window) {
            pump(1./30);
            if(window.occlusionState & NSWindowOcclusionStateVisible) visible++;
        }
    }
    if (window) pump(0.15);
    int64_t after8=direct8();
    Counts after=sample();
    NSScreen *s=window.screen;
    printf("case=%s format=%lu edr_request=%d readback_ok=%d levels=%d surface=0x%08x seconds=%.3f",
             name,(unsigned long)fmt,edr,checks,nlevels,fourcc,CACurrentMediaTime()-start);
    if (window) {
        printf(" metadata=%d",layer.EDRMetadata!=nil);
        if (before8>=0 && after8>=before8) printf(" direct8=%lld",(long long)(after8-before8));
        printf(" visible=%d presented=%d edr=%.3f potential=%.3f",visible,atomic_load(&shown[stage]),
             s.maximumExtendedDynamicRangeColorComponentValue,s.maximumPotentialExtendedDynamicRangeColorComponentValue);
        for (int i=0;i<N;i++) {
            if (after.value[i]<before.value[i]) return 2;
            printf(" %s=%lld",keys[i],(long long)(after.value[i]-before.value[i]));
        }
    }
    puts(""); fflush(stdout);
    return 0;
}
int main(int argc, const char **argv) { @autoreleasepool {
    BOOL live=argc==2 && strcmp(argv[1],"--window")==0;
    if(!live && !(argc==2 && strcmp(argv[1],"--offscreen")==0)) return 2;
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
    [NSApp finishLaunching];
    if (NSScreen.screens.count!=1 || ![NSScreen.screens.firstObject.localizedName isEqual:@"27M2U-D"]) return 2;
    NSScreen *s=NSScreen.screens.firstObject;
    id<MTLDevice> dev=MTLCreateSystemDefaultDevice();
    id<MTLCommandQueue> q=[dev newCommandQueue];
    if (!q) return 2;
    printf("device=%s window=%d display=%s\n",dev.name.UTF8String,live,s.localizedName.UTF8String);
    NSPanel *w=nil;
    if (live) {
        NSRect r=s.visibleFrame;
        NSRect rect=NSMakeRect(NSMidX(r)-W/(2*s.backingScaleFactor),NSMinY(r)+28,W/s.backingScaleFactor,H/s.backingScaleFactor);
        w=[[NSPanel alloc] initWithContentRect:rect styleMask:NSWindowStyleMaskBorderless|NSWindowStyleMaskNonactivatingPanel
                          backing:NSBackingStoreBuffered defer:NO screen:s];
        w.level=NSFloatingWindowLevel; w.ignoresMouseEvents=YES; w.hidesOnDeactivate=NO;
        w.hasShadow=NO; w.releasedWhenClosed=NO; w.backgroundColor=NSColor.darkGrayColor;
    }
    int rc=0;
    @try {
        rc=runCase(w,dev,q,MTLPixelFormatBGRA8Unorm,NO,"BGRA8",0);
        if (!rc) rc=runCase(w,dev,q,MTLPixelFormatBGR10A2Unorm,NO,"BGR10",1);
        if (!rc) rc=runCase(w,dev,q,MTLPixelFormatRGBA16Float,NO,"FP16",2);
        if (!rc) rc=runCase(w,dev,q,MTLPixelFormatRGBA16Float,YES,"FP16_EDR",3);
        if (!rc && live) rc=runCase(w,dev,q,MTLPixelFormatRGBA16Float,YES,"FP16_HDR10",4);
        if (!rc && live) rc=runCase(w,dev,q,MTLPixelFormatBGRA8Unorm,NO,"BGRA8_END",5);
    } @catch (NSException *e) { fprintf(stderr,"%s\n",e.reason.UTF8String); rc=2; }
    @finally { [w orderOut:nil]; [w close]; }
    return rc;
} }
