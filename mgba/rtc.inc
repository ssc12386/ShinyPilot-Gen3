/* SPDX-License-Identifier: MPL-2.0
 * Copyright (c) 2026 Ja5sWi3. See https://mozilla.org/MPL/2.0/. */
/* Included at the end of mGBA's libretro.c. Only the emulated RTC is changed.
   The console is back on wall time before any save is loaded by the game. */
__declspec(dllexport) void pilot_clock(int64_t seconds) {
    if (!core) return;
    core->rtc.override = seconds ? RTC_FIXED : RTC_NO_OVERRIDE;
    core->rtc.value = seconds * 1000LL;
}
__declspec(dllexport) unsigned pilot_read(unsigned address) {
    return core->busRead8(core, address);
}
