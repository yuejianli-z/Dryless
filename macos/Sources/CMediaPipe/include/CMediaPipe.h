#pragma once
#include <stdint.h>
#include <stddef.h>
typedef struct DLTracker DLTracker;
typedef struct { float x, y, z; } DLPoint;

// Serial use only. All input pixels are BGRA. Results never own a frame.
DLTracker *DLCreate(const char *library, const char *faceModel);
void DLClose(DLTracker *tracker);
void DLUnloadPerson(DLTracker *tracker);
// -1 on error, 0 on an empty frame, otherwise the number of copied landmarks.
int DLFind(DLTracker *, const uint8_t *, int width, int height, int stride,
           int64_t timestampMS, DLPoint *, int capacity);
// -1 unavailable, 0 uncertain, 1 present, 2 away.
int DLPerson(DLTracker *, const char *personModel, const uint8_t *, int width, int height, int stride);
