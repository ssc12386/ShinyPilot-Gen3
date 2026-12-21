/* Offline checks without a ROM. Build with zig cc -O2 test_roamer.c -o test.exe */
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <assert.h>
#include <stdio.h>
#include <stdint.h>

static uint8_t ewram[0x40000], iwram[0x8000];
static uint8_t *byteAt(unsigned a) {
    if (a >= 0x02000000 && a < 0x02040000) return ewram + (a - 0x02000000);
    assert(a >= 0x03000000 && a < 0x03008000);
    return iwram + (a - 0x03000000);
}
static unsigned pilot_read(unsigned a) { return *byteAt(a); }
static void put32(unsigned a, unsigned value) {
    for (int i=0; i<4; i++) *byteAt(a+i) = value >> (i*8);
}
#include "roamer.h"

int main(void) {
    wchar_t s[192];
    assert(!roamerText("XXXX", s, 192, 0));
    for (size_t i=0; i<sizeof(roamerGames)/sizeof(*roamerGames); i++) {
        const struct RoamerGame *g = &roamerGames[i];
        int k = g->game == KANTO, rs = g->game == RUBY_SAPPHIRE;
        unsigned b = rs ? g->block1 : 0x02010000, t = rs ? b-0x890 : 0x02018000;
        unsigned r = b + (k ? 0x30D0 : rs ? 0x3144 : 0x31DC);
        memset(ewram, 0, sizeof ewram);
        memset(iwram, 0, sizeof iwram);
        assert(!roamerText(g->code,s,192,0) && wcsstr(s,L"回到地图"));
        put32(g->callback,g->overworld);
        if (!rs) {
            put32(g->block1,0x0203FFF0);
            assert(!roamerText(g->code,s,192,0));
            put32(g->block1,b);
            put32(g->block1+4,t);
        }
        assert(!roamerText(g->code,s,192,0) && wcsstr(s,L"没有正在游走"));
        *byteAt(r+19) = 1;
        put32(r+8,k ? 243 : 408);
        put32(r,0x123B1EBF);
        put32(r+4,0x43214321);
        put32(t+10,7);
        *byteAt(g->location)=*byteAt(b+4)=k ? 3 : 0;
        *byteAt(g->location+1)=*byteAt(b+5)=k ? 39 : 34;
        assert(roamerText(g->code,s,192,0));
        assert(wcsstr(s,L"已同路") && wcsstr(s,L"闪光"));
        assert(wcsstr(s,k ? L"21号道路北段" : L"119号道路"));
        assert(wcsstr(s,g->game==EMERALD ? L"31/21/7/3/9/22" : L"31/5/0/0/0/0"));
        assert(roamerText(g->code,s,192,1) && !wcsstr(s,L"PID"));
        put32(t+10,8);
        *byteAt(b+5) = k ? 40 : 35;
        assert(!roamerText(g->code,s,192,0) && !wcsstr(s,L"闪光"));
        assert(wcsstr(s,k ? L"21号道路南段" : L"120号道路"));
        *byteAt(b+5) = *byteAt(g->location+1);
        *byteAt(b+4) = 11;
        assert(!roamerText(g->code,s,192,0) && wcsstr(s,L"非游走区域"));
        *byteAt(g->location+1) = k ? 40 : 31;
        assert(!roamerText(g->code,s,192,0) && wcsstr(s,L"等待"));
        *byteAt(r+19) = 0;
        assert(!roamerText(g->code,s,192,0) && !wcsstr(s,L"PID"));
        printf("PASS %s\n",g->code);
    }
    return 0;
}
