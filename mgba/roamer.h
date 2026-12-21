/* Read-only Gen III roaming status for the Windows player. The current route
 * is separate from the saved roamer. Sample both between emulated frames. */
#ifndef PILOT_ROAMER_H
#define PILOT_ROAMER_H

#include <stdint.h>
#include <string.h>
#include <wchar.h>

enum Region3 { RUBY_SAPPHIRE, EMERALD, KANTO };
struct RoamerGame {
    char code[5];
    enum Region3 game;
    uint32_t callback, overworld, block1, location;
};

/* Original v1.0 games. As in automation/tid_sid.py, check the overworld
 * callback first. The Continue screen already contains some save data.
 * RS has fixed save blocks. E/FR/LG relocate them when loading a map. */
static const struct RoamerGame roamerGames[] = {
    {"AXVJ", RUBY_SAPPHIRE, 0x030016E4, 0x08051619, 0x02025494, 0x02038FFA},
    {"AXPJ", RUBY_SAPPHIRE, 0x030016E4, 0x0805161D, 0x02025494, 0x02038FFA},
    {"AXVE", RUBY_SAPPHIRE, 0x03001774, 0x080543A5, 0x02025734, 0x02039302},
    {"AXPE", RUBY_SAPPHIRE, 0x03001774, 0x080543A9, 0x02025734, 0x02039302},
    {"BPEJ", EMERALD,       0x03002364, 0x080857C5, 0x03005AEC, 0x0203B952},
    {"BPEE", EMERALD,       0x030022C4, 0x08085E5D, 0x03005D8C, 0x0203BC86},
    {"BPRJ", KANTO,         0x03003134, 0x08055E75, 0x03005048, 0x0203F322},
    {"BPGJ", KANTO,         0x03003134, 0x08055E75, 0x03005048, 0x0203F322},
    {"BPRE", KANTO,         0x030030F4, 0x080565B5, 0x03005008, 0x0203F3AE},
    {"BPGE", KANTO,         0x030030F4, 0x080565B5, 0x03005008, 0x0203F3AE},
};

static uint32_t roam16(uint32_t a) {
    return pilot_read(a) | (pilot_read(a + 1) << 8);
}
static uint32_t roam32(uint32_t a) {
    return roam16(a) | (roam16(a + 2) << 16);
}

/* Keep north and south Route 21 distinct for the actual encounter check. */
static const wchar_t *roamMap(int kanto, unsigned group, unsigned n, wchar_t *buf) {
    static const wchar_t *const towns[] = {
        L"橙华市", L"凯那市", L"紫堇市", L"卡那兹市", L"茵郁市", L"水静市", L"绿岭市", L"琉璃市",
        L"彩幽市", L"未白镇", L"古玫镇", L"武斗镇", L"釜炎镇", L"秋叶镇", L"绿荫镇", L"暮水镇"
    };
    static const wchar_t *const cities[] = {
        L"真新镇", L"常青市", L"深灰市", L"华蓝市", L"紫苑镇", L"枯叶市", L"玉虹市", L"浅红市",
        L"红莲镇", L"石英高原", L"金黄市", L"金黄市", L"一之岛", L"二之岛", L"三之岛", L"四之岛",
        L"五之岛", L"七之岛", L"六之岛"
    };
    if (group != (kanto ? 3 : 0)) return L"非游走区域";
    if (!kanto && n < 16) return towns[n];
    if (kanto && n < 19) return cities[n];
    if (n > (kanto ? 44 : 49)) return L"非游走区域";
    if (kanto && n == 39) return L"21号道路北段";
    if (kanto && n == 40) return L"21号道路南段";
    swprintf(buf, 16, L"%u号道路", kanto ? n - (n > 40 ? 19 : 18) : n + 85);
    return buf;
}

/* Returns true only for an active target on the player's exact map. */
static int roamerText(const char *romCode, wchar_t *text, size_t len, int compact) {
    const struct RoamerGame *g = NULL;
    for (size_t i = 0; i < sizeof(roamerGames)/sizeof(*roamerGames); ++i)
        if (!strcmp(romCode, roamerGames[i].code)) { g = &roamerGames[i]; break; }
    if (!g) {
        swprintf(text, len, L"游走追踪暂不支持此版本");
        return 0;
    }
    swprintf(text, len, L"游走追踪  ·  回到地图后自动刷新");
    if (roam32(g->callback) != g->overworld) return 0;
    int rs = g->game == RUBY_SAPPHIRE, kanto = g->game == KANTO;
    uint32_t sb1 = rs ? g->block1 : roam32(g->block1);
    uint32_t sb2 = rs ? sb1 - 0x890 : roam32(g->block1 + 4);
    if (sb1 < 0x02000000 || sb1 > 0x0203C000 || sb2 < 0x02000000 ||
        sb2 > 0x0203F000 || ((sb1 | sb2) & 3)) return 0;
    uint32_t r = sb1 + (rs ? 0x3144 : kanto ? 0x30D0 : 0x31DC);
    if (pilot_read(r + 19) != 1) {
        swprintf(text, len, L"当前没有正在游走的宝可梦");
        return 0;
    }
    unsigned species = roam16(r + 8);
    const wchar_t *name = kanto ?
        (species == 243 ? L"雷公" : species == 244 ? L"炎帝" : species == 245 ? L"水君" : NULL) :
        (species == 407 ? L"拉帝亚斯" : species == 408 ? L"拉帝欧斯" : NULL);
    unsigned group = pilot_read(g->location), n = pilot_read(g->location + 1);
    if (!name || group != (kanto ? 3 : 0) ||
        (kanto ? (n < 19 || n > 44 || n == 40) : (n < 25 || n > 49 || (n > 26 && n < 32)))) {
        swprintf(text, len, L"等待游戏更新游走位置…");
        return 0;
    }
    unsigned pg = pilot_read(sb1 + 4), pn = pilot_read(sb1 + 5);
    int same = pg == group && pn == n;
    wchar_t target[16], player[16], detail[128];
    const wchar_t *route = roamMap(kanto, group, n, target);
    const wchar_t *here = roamMap(kanto, pg, pn, player);
    uint32_t pid = roam32(r + 4), id = roam32(sb2 + 10);
    unsigned shiny = ((pid ^ id ^ (pid >> 16) ^ (id >> 16)) & 0xFFFF) < 8;
    /* Only Emerald uses all 32 bits of the IV field when starting a battle. */
    uint32_t iv = g->game == EMERALD ? roam32(r) : pilot_read(r);
    if (compact)
        swprintf(detail, 128, same ? L"已同路" : L"你在 %ls", here);
    else
        swprintf(detail, 128, L"Lv.%u    HP %u    遇敌个体值  %u/%u/%u/%u/%u/%u    PID %08X",
                 pilot_read(r + 12), roam16(r + 10), iv & 31, iv >> 5 & 31, iv >> 10 & 31,
                 iv >> 20 & 31, iv >> 25 & 31, iv >> 15 & 31, pid);
    swprintf(text, len, L"%ls%ls  ·  %ls%ls%ls\r\n%ls", shiny ? L"★ 闪光 " : L"", name, route,
             compact ? L"" : same ? L"    已同路" : L"    你在 ", compact || same ? L"" : here, detail);
    return same;
}
#endif
