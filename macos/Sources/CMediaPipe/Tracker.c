#include "CMediaPipe.h"
#include <stdbool.h>
#include <dlfcn.h>
#include <math.h>
#include <stdlib.h>

// Private ABI of the pinned MediaPipe Tasks 0.10.33 macOS arm64 distribution.
// The packaging step checks the library digest before signing. Update these
// declarations together with its tasks/python/*_c.py and vision bindings.
typedef struct {
    const char *buffer; uint32_t length; const char *path;
    int delegate, host, system; const char *version;
} Base;
typedef struct {
    Base base; int mode, count; float detection, presence, tracking;
    bool blend, matrix; void (*callback)(void);
} FaceOptions;
typedef struct {
    Base base; int mode; const char *locale;
    bool confidence, category; void (*callback)(void);
} MaskOptions;
typedef struct {
    float x,y,z; bool hasVisibility; float visibility;
    bool hasPresence; float presence; const char *name;
} Landmark;
typedef struct { Landmark *points; uint32_t count; } Landmarks;
typedef struct {
    Landmarks *faces; uint32_t count; void *blend; uint32_t blends;
    void *matrices; uint32_t transforms;
} FaceResult;
typedef struct {
    void **masks; uint32_t count; void *category; uint32_t hasCategory;
    float *quality; uint32_t qualities;
} MaskResult;
_Static_assert(sizeof(Base)==48 && sizeof(Landmark)==40 && sizeof(FaceOptions)==80 &&
               sizeof(MaskOptions)==80 && sizeof(FaceResult)==48 && sizeof(MaskResult)==48,
               "Unsupported MediaPipe ABI");
struct DLTracker {
    void *lib, *face, *person;
    int (*MpImageCreateFromUint8Data)(int,int,int,const uint8_t *,int,void **,char **);
    int (*MpImageDataFloat32)(void *,const float **,char **);
    int (*MpImageGetWidth)(void *), (*MpImageGetHeight)(void *), (*MpImageGetChannels)(void *);
    void (*MpImageFree)(void *), (*MpErrorFree)(void *);
    int (*MpFaceLandmarkerCreate)(const FaceOptions *, void **, char **);
    int (*MpFaceLandmarkerDetectForVideo)(void *,void *,void *,int64_t,FaceResult *,char **);
    void (*MpFaceLandmarkerCloseResult)(FaceResult *);
    int (*MpFaceLandmarkerClose)(void *,char **);
    int (*MpImageSegmenterCreate)(const MaskOptions *,void **,char **);
    int (*MpImageSegmenterSegmentImage)(void *,void *,void *,MaskResult *,char **);
    void (*MpImageSegmenterCloseResult)(MaskResult *);
    int (*MpImageSegmenterClose)(void *,char **);
};

static void clearError(DLTracker *t, char **err) {
    if (*err) { t->MpErrorFree(*err); *err = NULL; }
}

DLTracker *DLCreate(const char *library, const char *model) {
    if (!library || !model) return NULL;
    DLTracker *t = calloc(1,sizeof(*t));
    if (!t) return NULL;
    // MediaPipe's calculators register process-wide. Keep the image loaded.
    t->lib = dlopen(library, RTLD_NOW | RTLD_LOCAL | RTLD_NODELETE);
    if (!t->lib) { free(t); return NULL; }
#define LOAD(fn) if (!(t->fn = dlsym(t->lib, #fn))) { dlclose(t->lib); free(t); return NULL; }
    LOAD(MpImageCreateFromUint8Data)
    LOAD(MpImageDataFloat32)
    LOAD(MpImageGetWidth)
    LOAD(MpImageGetHeight)
    LOAD(MpImageGetChannels)
    LOAD(MpImageFree)
    LOAD(MpErrorFree)
    LOAD(MpFaceLandmarkerCreate)
    LOAD(MpFaceLandmarkerDetectForVideo)
    LOAD(MpFaceLandmarkerCloseResult)
    LOAD(MpFaceLandmarkerClose)
    LOAD(MpImageSegmenterCreate)
    LOAD(MpImageSegmenterSegmentImage)
    LOAD(MpImageSegmenterCloseResult)
    LOAD(MpImageSegmenterClose)
#undef LOAD
    FaceOptions o = {.base={.path=model,.system=2},.mode=2,.count=1,
                     .detection=.3f,.presence=.3f,.tracking=.3f};
    char *error = NULL;
    int status=t->MpFaceLandmarkerCreate(&o,&t->face,&error);
    clearError(t,&error);
    if (status || !t->face) { DLClose(t); return NULL; }
    return t;
}

void DLUnloadPerson(DLTracker *t) {
    if (t && t->person) {
        char *err = NULL;
        t->MpImageSegmenterClose(t->person,&err);
        clearError(t,&err);
        t->person=NULL;
    }
}
void DLClose(DLTracker *t) {
    if (!t) return;
    DLUnloadPerson(t);
    if (t->face) {
        char *err = NULL;
        t->MpFaceLandmarkerClose(t->face,&err);
        clearError(t,&err);
    }
    dlclose(t->lib);
    free(t);
}

static void *rgbImage(DLTracker *t, const uint8_t *pixels, int w,int h,int stride,bool small) {
    if (!pixels || w<2 || h<2 || w>8192 || h>8192 || stride<w*4) return NULL;
    int width=small ? 256 : w;
    int height=small ? (int)fmax(96,fmin(256,nearbyint(h*256./w))) : h;
    int count=width*height*3;
    uint8_t *rgb=malloc(count);
    if (!rgb) return NULL;
    for (int y=0;y<height;++y) {
        uint8_t *out=rgb+y*width*3;
        if (!small) {
            const uint8_t *in=pixels+(size_t)y*stride;
            for (int x=0;x<w;++x, in+=4,out+=3) {
                out[0]=in[2]; out[1]=in[1]; out[2]=in[0];
            }
            continue;
        }
        double fy=fmax(0,fmin(h-1,(y+.5)*h/height-.5));
        int iy=(int)fy;
        const uint8_t *top=pixels+(size_t)iy*stride;
        const uint8_t *bottom=iy+1<h ? top+stride : top;
        for (int x=0;x<width;++x) {
            double fx=fmax(0,fmin(w-1,(x+.5)*w/width-.5));
            int ix=(int)fx;
            for (int k=2;k>=0;--k) {
                int a=ix*4+k,b=ix+1<w ? a+4 : a;
                double p=top[a]+(top[b]-top[a])*(fx-ix);
                double q=bottom[a]+(bottom[b]-bottom[a])*(fx-ix);
                *out++=(uint8_t)lrint(p+(q-p)*(fy-iy));
            }
        }
    }
    void *image = NULL; char *err=NULL;
    int status=t->MpImageCreateFromUint8Data(1,width,height,rgb,count,&image,&err);
    free(rgb);
    clearError(t,&err);
    return status ? NULL : image;
}

int DLFind(DLTracker *t,const uint8_t *p,int w,int h,int stride,int64_t ms,DLPoint *out,int capacity) {
    if (!t || !out || capacity<=0) return -1;
    void *image=rgbImage(t,p,w,h,stride,false);
    if (!image) return -1;
    FaceResult result={0}; char *err=NULL;
    int status=t->MpFaceLandmarkerDetectForVideo(t->face,image,NULL,ms,&result,&err);
    t->MpImageFree(image);
    clearError(t,&err);
    if (status) return -1;
    int count=0;
    if (result.count && result.faces) {
        Landmarks face=result.faces[0];
        count=face.count>(uint32_t)capacity ? capacity : (int)face.count;
        for (int i=0;i<count;++i) {
            Landmark m=face.points[i];
            bool ok=(!m.hasVisibility || m.visibility>=.5f) && (!m.hasPresence || m.presence>=.5f);
            out[i]=(DLPoint){ok ? m.x : NAN,m.y,m.z};
        }
    }
    t->MpFaceLandmarkerCloseResult(&result);
    return count;
}

int DLPerson(DLTracker *t,const char *model,const uint8_t *p,int w,int h,int stride) {
    if (!t || !model) return -1;
    char *err=NULL;
    if (!t->person) {
        MaskOptions options={.base={.path=model,.system=2},.mode=1,.locale="",.confidence=true};
        int status=t->MpImageSegmenterCreate(&options,&t->person,&err);
        clearError(t,&err);
        if (status || !t->person) return -1;
    }
    void *image=rgbImage(t,p,w,h,stride,true);
    if (!image) return -1;
    MaskResult result={0};
    int status=t->MpImageSegmenterSegmentImage(t->person,image,NULL,&result,&err);
    t->MpImageFree(image);
    clearError(t,&err);
    if (status) return -1;
    int vote=-1;
    if (result.count && result.masks && result.masks[0]) {
        void *mask=result.masks[0];
        int n=t->MpImageGetWidth(mask)*t->MpImageGetHeight(mask);
        const float *v=NULL;
        if (n>0 && t->MpImageGetChannels(mask)==1 && !t->MpImageDataFloat32(mask,&v,&err) && v) {
            int strong=0, weak=0;
            for (int i=0;i<n;++i) { strong+=v[i]>=.85f; weak+=v[i]>=.60f; }
            vote=strong>=.025*n ? 1 : (strong<.006*n && weak<.02*n ? 2 : 0);
        }
        clearError(t,&err);
    }
    t->MpImageSegmenterCloseResult(&result);
    return vote;
}
