// SPDX-License-Identifier: GPL-3.0-only
#pragma once
// Local experiment for the 27M2U-D. Use only unscaled 4K modes at 30/60 Hz.
// Timing support is not a guarantee of link bandwidth. NVKMS still validates the mode set.
static inline bool nvrmHdr30Raster(const IODetailedTimingInformationV2 &d)
{
    if (d.horizontalActive != 3840 || d.verticalActive != 2160 || d.horizontalScaled || d.verticalScaled ||
        d.scalerFlags || d.dscCompressedBitsPerPixel || d.dscSliceWidth || d.dscSliceHeight ||
        (d.signalConfig & kIOInterlacedCEATiming) || !d.horizontalBlanking || !d.verticalBlanking ||
        d.horizontalBlanking > 4096 || d.verticalBlanking > 2160 || d.pixelClock > 594000000ull ||
        (d.dynamicRange && d.dynamicRange != kIODynamicRangeSDR && d.dynamicRange != kIODynamicRangeHDR10) ||
        (d.bitsPerColorComponent && d.bitsPerColorComponent != kIOBitsPerColorComponent10) ||
        (d.pixelEncoding && d.pixelEncoding != kIOPixelEncodingRGB444)) return false;
    const UInt64 total = (UInt64)(3840 + d.horizontalBlanking) * (2160 + d.verticalBlanking);
    const UInt64 mhz = (d.pixelClock * 1000 + total / 2) / total;
    return (mhz >= 29950 && mhz <= 30050) || (mhz >= 59900 && mhz <= 60100);
}

// The 27M2U-D boot trace requests 0x50000 at index 0. Scope the new
// single-format contract to this exact unscaled 4K60 timing. Index zero
// remains 8 bpc for the console, SDR, scaled modes and the 29.97 Hz control.
static inline bool nvrmHdr4Primary10(const IODetailedTimingInformationV2 &d)
{
    return d.detailedTimingModeID == 0x50000 && d.dynamicRange == kIODynamicRangeHDR10 &&
           d.pixelEncoding == kIOPixelEncodingRGB444 && d.colorimetry == kIOColorimetryBT2100 &&
           d.bitsPerColorComponent == kIOBitsPerColorComponent10 &&
           d.pixelClock == 594000000ull && d.horizontalBlanking == 560 &&
           d.verticalBlanking == 90 && nvrmHdr30Raster(d);
}
