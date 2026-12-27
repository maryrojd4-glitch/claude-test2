/* ei_inv_grid.asi - ЭТАП A: рюкзак «Экипировка» сеткой COLS x ROWS (по макету 4 x 6) вместо одного ряда из 7 ячеек.
 * Меняет игру! Перед установкой проверяются байты КАЖДОЙ правки; если хоть одна не совпала - не меняется ничего.
 * Что делает (все адреса из docs/inventory-analysis.md, раздел 11):
 *  1. область нажатия №8 (0x62052E) = прямоугольник сетки;
 *  2. GetItemAt (0x621FA4): индекс предмета по (строка, столбец) вместо (x-50)/100;
 *  3. предел прокрутки (0x620D96 и 0x621BCD): строк = ceil(N/COLS)-ROWS (прокрутка идёт строками);
 *  4. отрисовка: render 0x621B50 вызывается 3 раза за кадр (по 8 предметов), 0x5ECA10 получает x,y,масштаб ячейки сетки;
 *     подписи количества (0x5FDE20 из render) на этом этапе отключены.
 * Настройки: ei_inv_grid.ini рядом с .asi. Журнал: inv_grid.log. Удалить плагин = игра как раньше. */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdarg.h>

static int COLS = 4, ROWS = 6, X0 = 8, Y0 = 107, PX = 48, PY = 45, SCALE100 = 50;
static HANDLE logf = INVALID_HANDLE_VALUE;
static volatile LONG nlog = 0;
static void lg(const char* fmt, ...) {
    char b[400]; va_list ap; va_start(ap, fmt); int n = wvsprintfA(b, fmt, ap); va_end(ap);
    DWORD w; if (logf != INVALID_HANDLE_VALUE && nlog < 3000) { InterlockedIncrement(&nlog); WriteFile(logf, b, n, &w, NULL); }
}

BYTE *tr_render, *tr_item, *tr_text, *tr_quad, *tr_inside, *tr_blit, *tr_wheel, *tr_bdraw, *tr_surf, *tr_area;
volatile int g_pass = -1, g_call = 0;
volatile DWORD g_win = 0;
static float g_cx = 0, g_cy = 0, g_f = 1;
/* v8: перенос блока параметров (поверхность 0x1D8, 200x300) в нижнюю полосу тремя «колонками» 200x100 */
static int BLK_ON = 1, BLK_X = 0, BLK_Y = 500, COLW = 190;
static int COLX[4] = {52, 235, 400, 565};             /* начала 4 колонок блока (локальный x=0 колонки) */
static int TABS_ON = 1, TAB_X = 6, TAB_Y = 378, TAB_P = 31, FRAMES_ON = 1;
static int DBG = 0;
static volatile int g_fr_done = 0;
static DWORD g_fr_ctx = 0, g_fr_handle = 0, g_fr_tab = 0, g_fr_args[10];
static int g_fr_pending = 0;
static DWORD g_fr_tex = 0;
static int g_scrw = 1024;                                       /* ширина экрана (из полноэкранной поверхности) */
static void* g_retq = 0;
static float tab_size(void) {                                   /* 40 текселей значка = 40 пикселей экрана */
    float s = 40.0f * 800.0f / (float)g_scrw;
    if (DBG == 7) return 40.0f;
    return s < 30.0f ? 30.0f : (s > 31.25f ? 31.25f : s);
}
static DWORD g_blk = 0;
static const int BAND_Y0[4] = {0, 60, 155, 250};                   /* локальные y начала четырёх колонок */
static int band_of(int ly) { return ly < 60 ? 0 : (ly < 155 ? 1 : (ly < 250 ? 2 : 3)); }

/* ---------- вызываются из заглушек (cdecl) ---------- */
int __cdecl gi_idx(DWORD self, int x, int y) {
    DWORD mode = *(DWORD*)(self + 0x150);
    if (mode > 5) return -1;
    float s = *(float*)(self + 0x15c + 4 * mode);
    int base = (int)s; if (base < 0) base = 0;
    if (x < X0 || y < Y0) return -1;
    int col = (x - X0) / PX, row = (y - Y0) / PY;
    if (col >= COLS || row >= ROWS) return -1;
    return (base + row) * COLS + col;
}
int __cdecl clamp_rows(int n) { if (n < 0) n = 0; return (n + COLS - 1) / COLS - ROWS + 7; }   /* затем игра вычтет 7 */

void __cdecl item_fix(DWORD* st) {      /* st: [0]=предмет, +4=x, +8=y, +0x0C=масштаб (float), +0x10=100.0, +0x14=ctx (не трогать) */
    int k = g_pass * 8 + g_call; g_call++;
    if (IsBadReadPtr(st, 0x20) || IsBadWritePtr(st, 0x20)) { lg("item_fix: bad struct %08x\r\n", (DWORD)st); return; }
    if (g_pass < 0) return;
    float* fx = (float*)((BYTE*)st + 0x04); float* fy = (float*)((BYTE*)st + 0x08); float* fs = (float*)((BYTE*)st + 0x0c);
    int col = k % COLS, row = k / COLS;
    float ox = *fx, oy = *fy, os = *fs;
    if (row >= ROWS) { *fx = -3000.0f; g_cx = -3000.0f; g_cy = *fy; g_f = 1.0f; return; }
    *fx = (float)X0 + (float)PX * (col + 0.5f);
    *fy = (float)Y0 + (float)PY * (row + 0.5f);
    (void)fs; g_f = (float)SCALE100 / 100.0f;
    *(float*)((BYTE*)st + 0x10) = 100.0f * g_f;   /* размер: модель масштабируется size*z, z не трогаем */
    g_cx = *fx; g_cy = *fy;
    static int nitem = 0; if (nitem++ < 24) lg("item k=%d cell=(%d,%d) was x=%d y=%d sc=%d/100 -> x=%d y=%d sc=%d/100 w=%d ctx=%d\r\n", k, col, row, (int)ox, (int)oy, (int)(os * 100), (int)*fx, (int)*fy, (int)(g_f * 100), (int)*(float*)((BYTE*)st + 0x10), (int)st[5]);
}

/* thiscall-вызов оригинала: ecx=self, 1 аргумент в стеке (ret 4 у оригинала). Оригинал портит ecx/eax/edx (в прошлой версии из-за
 * необъявленного изменения ecx второй проход получал ecx=адрес стека -> падение 0x621B74) */
__attribute__((naked)) void call_orig_render(DWORD self, DWORD arg) {
    __asm__ volatile("movl 4(%%esp), %%ecx\n pushl 8(%%esp)\n call *_tr_render\n ret\n" ::);
}
int __cdecl render_wrap(DWORD self, DWORD arg) {
    g_win = self;
    DWORD mode = *(DWORD*)(self + 0x150);
    if (mode > 5) { call_orig_render(self, arg); return 1; }
    float* slot = (float*)(self + 0x15c + 4 * mode);
    float s = *slot; int base = (int)s; if (base < 0) base = 0;
    { static DWORD lk[6]; DWORD k1 = *(DWORD*)(self + 0x188), k2 = *(DWORD*)(self + 0x1A0), k3 = (DWORD)(int)(s * 100), k4 = *(DWORD*)(self + 0x174), k5 = *(DWORD*)(self + 0x154);
      if (lk[0] != k1 || lk[1] != k2 || lk[2] != k3 || lk[3] != k4 || lk[4] != k5 || lk[5] != mode) {
          lk[0] = k1; lk[1] = k2; lk[2] = k3; lk[3] = k4; lk[4] = k5; lk[5] = mode;
          lg("STATE mode=%u size188=%u count1A0=%u scroll*100=%d pending=%08x lock=%u\r\n", mode, k1, k2, (int)k3, k4, k5); } }
    g_fr_done = 0;
    int passes = (COLS * ROWS + 7) / 8;
    for (int p = 0; p < passes; p++) {
        *slot = (float)(base * COLS + 8 * p);
        g_pass = p; g_call = 0;
        call_orig_render(self, arg);
    }
    g_pass = -1;
    *slot = s;
    return 1;
}

/* плоские квадраты предмета 0x5E70E0 (из 0x5ED1D0 и 0x5ED6BC): аргументы [1]=z,[2]=100,[3..6]=x1,y1,x2,y2 в экранных координатах,
 * фиксированные +-35 -> масштабируем вокруг центра предмета (g_cx,g_cy) */
static DWORD seen[1024]; static int nseen = 0;
static int first_time(DWORD key) {          /* журнал: каждая уникальная запись один раз */
    for (int i = 0; i < nseen; i++) if (seen[i] == key) return 0;
    if (nseen < 1024) seen[nseen++] = key;
    return 1;
}
void call_quad(void* ecx, DWORD* a);
void* thiscall1(void* fn, void* ecx, DWORD a);
void thiscall3(void* fn, void* ecx, const char* a, int b, int c);
static DWORD ctx_of(DWORD* sp) { return sp[-7]; }               /* esi в месте вызова (pushal) */
static DWORD g_cap_l, g_cap_r;
static DWORD load_tex(DWORD ctx, const char* name) {            /* 0x5FEF20: элемент.добавить текстуру по имени */
    if (!ctx || IsBadReadPtr((void*)(size_t)(ctx + 0xF8), 12)) return 0;
    int n0 = *(int*)(size_t)(ctx + 0xFC);
    thiscall3((void*)0x5FEF20, (void*)(size_t)ctx, name, 3, 0);
    int n = *(int*)(size_t)(ctx + 0xFC);
    DWORD* list = (DWORD*)(size_t)*(DWORD*)(size_t)(ctx + 0xF8);
    if (n != n0 + 1 || n > 64 || IsBadReadPtr(list, n * 4)) return 0;
    return list[n - 1];
}
void __cdecl quad_fix(DWORD* sp, DWORD ecx, DWORD ebp) {
    if (DBG == 9 && !IsBadReadPtr(sp, 0x30)) {
        float* q = (float*)(sp + 3);
        DWORD key = sp[0] * 31u + (DWORD)(int)q[0] * 7u + (DWORD)(int)q[1] * 131u + sp[7] * 1009u + sp[8] * 17u;
        if (q[0] < 60 && q[3] > 505 && q[1] < 600 && first_time(key))
            lg("LEFT ret=%08x batch=%08x q=%d,%d,%d,%d uv=%d,%d,%d,%d pass=%d\r\n", sp[0], ecx, (int)q[0], (int)q[1], (int)q[2], (int)q[3], (int)sp[7], (int)sp[8], (int)sp[9], (int)sp[10], g_pass);
    }
    if (g_pass < 0) {
        if (DBG == 9 && !IsBadReadPtr(sp, 0x30)) {      /* разведка: все квадраты левой панели */
            float* q = (float*)(sp + 3);
            if ((q[0] < 210 && q[2] > 0 && q[3] > 95 && q[1] < 505) || q[3] > 505)
                lg("ALL ret=%08x batch=%08x q=%d,%d,%d,%d z10=%d uv=%d,%d,%d,%d\r\n", sp[0], ecx, (int)q[0], (int)q[1], (int)q[2], (int)q[3], (int)(*(float*)(sp + 1) * 10), (int)sp[7], (int)sp[8], (int)sp[9], (int)sp[10]);
        }
        if (FRAMES_ON && sp[0] == 0x620800 && ecx && !IsBadReadPtr(sp, 0x30)) {      /* подложка сетки: запоминаем элемент, создаём позже */
            g_fr_ctx = sp[-7]; g_fr_handle = sp[-4]; g_fr_tab = ecx;               /* esi и ebx в месте вызова (pushal) */
            memcpy(g_fr_args, sp + 1, 40); g_fr_pending = 1;
            /* textures\\eigrid.bmp рядом с игрой; если файла нет, игра отдаёт белую заглушку, поэтому проверяем сами */
            g_fr_tex = load_tex(ctx_of(sp), GetFileAttributesA("textures\\eigrid.bmp") != INVALID_FILE_ATTRIBUTES ? "eigrid" : "InventoryM01");
            lg("GRIDTEX %08x scrw=%d\r\n", g_fr_tex, g_scrw);
        }
        if (sp[0] == 0x6205a3) g_cap_l = ecx;        /* крышки нижней полосы: запоминаем спрайты, картинку меняем позже */
        if (sp[0] == 0x6205fc) g_cap_r = ecx;
        if (sp[0] == 0x620800 && g_cap_l && g_cap_r && !IsBadReadPtr((void*)(size_t)(g_cap_l + 0x280), 4) && !IsBadReadPtr((void*)(size_t)(g_cap_r + 0x280), 4)) {
            lg("CAPTEX left=%08x right=%08x\r\n", *(DWORD*)(size_t)(g_cap_l + 0x280), *(DWORD*)(size_t)(g_cap_r + 0x280));
            /* у левой крышки картинка со стрелкой в убранную ленту: берём картинку правой, uv у левой уже зеркальные */
            *(DWORD*)(size_t)(g_cap_l + 0x280) = *(DWORD*)(size_t)(g_cap_r + 0x280);
        }
        if (TABS_ON && sp[0] >= 0x620650 && sp[0] <= 0x620800 && !IsBadReadPtr(sp, 0x30)) {      /* 6 значков вкладок -> ряд под сеткой */
            static const DWORD tr[6] = {0x620650, 0x6206A4, 0x6206F8, 0x620750, 0x6207A8, 0x620800};
            for (int i = 0; i < 6; i++) if (sp[0] == tr[i]) {
                float* q = (float*)(sp + 3);
                float sz = tab_size();
                q[0] = (float)TAB_X + 0.25f + sz * (float)i; q[2] = q[0] + sz; q[1] = (float)TAB_Y + 0.125f; q[3] = q[1] + sz;
                lg("MOVETAB quad %d -> %d,%d\r\n", i, TAB_X + TAB_P * i, TAB_Y);
            }
            return;
        }
        if (BLK_ON && sp[0] >= 0x622EA0 && sp[0] < 0x623180 && !IsBadReadPtr(sp, 0x30)) {      /* 12 спрайтов блока параметров при создании */
            float* q = (float*)(sp + 3);
            int b = band_of((int)q[1] - 100);
            float dx = (float)COLX[b], dy = (float)(BLK_Y - 100 - BAND_Y0[b]) ;
            lg("MOVEQ ret=%08x band=%d (%d,%d)->(%d,%d)\r\n", sp[0], b, (int)q[0], (int)q[1], (int)(q[0] + dx), (int)(q[1] + dy));
            q[0] += dx; q[2] += dx; q[1] += dy; q[3] += dy;
            if (sp[0] == 0x622f25 || sp[0] == 0x622f63) *(float*)(sp + 1) = 3.5f;   /* плашка имени: z между краевой крышкой (3) и полосой (иначе её скрывает камень полосы) */
            return;
        }
        if (((sp[0] >= 0x620380 && sp[0] < 0x620960) || (sp[0] >= 0x622000 && sp[0] < 0x626400) || (sp[0] >= 0x5ee000 && sp[0] < 0x5ef000)) && !IsBadReadPtr(sp, 0x30)) {       /* проба: все плоские квадраты вне сетки */
            float* q = (float*)(sp + 3);
            DWORD key = sp[0] * 31u + (DWORD)(int)q[0] * 7u + (DWORD)(int)q[1] * 131u + (DWORD)(int)q[2] * 17u + (DWORD)(int)q[3] * 257u;
            if (first_time(key)) lg("QUAD this=? ret=%08x x1=%d y1=%d x2=%d y2=%d z=%d uv=%d,%d,%d,%d\r\n", sp[0], (int)q[0], (int)q[1], (int)q[2], (int)q[3], (int)*(float*)(sp + 1), (int)sp[7], (int)sp[8], (int)sp[9], (int)sp[10]);
        }
        return;
    }
    if (sp[0] != 0x5ED1D5 && sp[0] != 0x5ED6C1) return;
    float* q = (float*)(sp + 3);
    q[0] = g_cx + (q[0] - g_cx) * g_f; q[2] = g_cx + (q[2] - g_cx) * g_f;
    q[1] = g_cy + (q[1] - g_cy) * g_f; q[3] = g_cy + (q[3] - g_cy) * g_f;
}
typedef void (__fastcall *cvt_t)(void* ecx, void* edx, POINT* p);
int __cdecl inside_grid(DWORD self, int x, int y);
int __cdecl inside_grid_only(DWORD self, int x, int y);
static int WHEEL_ROWS = 0;
int __cdecl wheel_fix(DWORD self, DWORD a2, DWORD a3, DWORD a4) {
    DWORD win = self - 0x94;
    int inside = (win == g_win) && inside_grid_only(win, (int)(short)a3, (int)(short)a4);
    lg("WHEEL self=%08x a2=%08x a3=%08x a4=%08x inside=%d\r\n", self, a2, a3, a4, inside);
    if (!inside) return 0;
    int delta = (short)(a2 & 0xFFFF); if (!delta) return 1;
    DWORD mode = *(DWORD*)(win + 0x150); if (mode > 5) return 1;
    int n = (int)*(DWORD*)(win + 0x1A0); if (n < 0) n = 0;
    int mx = (n + COLS - 1) / COLS - ROWS; if (mx < 0) mx = 0;
    float* slot = (float*)(win + 0x15c + 4 * mode);
    int b = (int)*slot; int step = WHEEL_ROWS > 0 ? WHEEL_ROWS : ROWS;
    b += delta > 0 ? -step : step; if (b < 0) b = 0; if (b > mx) b = mx;
    lg("WHEEL delta=%d n=%d max=%d -> base=%d\r\n", delta, n, mx, b);
    *slot = (float)b;
    return 1;
}
static int g_tabrect = 0;
int __cdecl inside_grid_only(DWORD self, int x, int y) { g_tabrect = 0; int r = inside_grid(self, x, y); return r && !g_tabrect; }
int __cdecl inside_grid(DWORD self, int x, int y) {
    if (!g_win || self != g_win || IsBadReadPtr((void*)(size_t)self, 0x200)) return 0;
    if (*(DWORD*)(self + 0xE8) == 0) return 0;
    DWORD tf = *(DWORD*)(self + 0x98); if (!tf) return 0;
    POINT p; p.x = x; p.y = y;
    ((cvt_t)(size_t)0x5F7E00)((void*)(size_t)tf, 0, &p);
    if (TABS_ON && p.x >= TAB_X && p.x < TAB_X + 5 * TAB_P + 31 && p.y >= TAB_Y && p.y < TAB_Y + 31) { g_tabrect = 1; return 1; }   /* ряд значков вкладок */
    return p.x >= X0 && p.x < X0 + COLS * PX && p.y >= Y0 && p.y < Y0 + ROWS * PY;
}


/* v7: проба текстов и поверхностей левого блока (только журнал) */
static void put_str(char* d, DWORD p) {
    d[0] = 0;
    if (p < 0x10000 || IsBadReadPtr((void*)(size_t)p, 24)) return;
    const unsigned char* s = (const unsigned char*)(size_t)p; int i = 0;
    for (; i < 23 && s[i] >= 32; i++) d[i] = (char)s[i];
    d[i] = 0;
}
void __cdecl text_fix(DWORD ecx, DWORD* sp) {
    static int r[4];
    DWORD ret = sp[0];
    if (ret < 0x623880 || ret >= 0x625200 || IsBadReadPtr(sp, 28)) return;
    int* o = (int*)(size_t)sp[2];
    if (!o || IsBadReadPtr(o, 16)) return;
    if (!BLK_ON || !g_blk || ecx != g_blk) { if (first_time(ret * 3u + 0x3300001u)) lg("TEXT-OTHER ret=%08x ecx=%08x blk=%08x\r\n", ret, ecx, g_blk); return; }
    int b = band_of(o[1]);
    r[0] = o[0] + COLX[b]; r[1] = o[1] - BAND_Y0[b]; r[2] = o[2] + COLX[b]; r[3] = o[3] - BAND_Y0[b];
    if (first_time(ret * 3u + 0x3300000u + (DWORD)o[1] * 977u)) lg("MOVET ret=%08x band=%d (%d,%d,%d,%d)->(%d,%d,%d,%d)\r\n", ret, b, o[0], o[1], o[2], o[3], r[0], r[1], r[2], r[3]);
    sp[2] = (DWORD)(size_t)r;
}
void __cdecl surf_fix(DWORD ecx, DWORD* sp) {
    if (sp[0] != 0x622E5D || IsBadReadPtr(sp, 36)) return;
    if (!BLK_ON) return;
    if (sp[2] != 0 || sp[3] != 100 || sp[4] != 200 || sp[5] != 400) { lg("SURF block: unexpected rect, not moved\r\n"); return; }
    g_blk = ecx;
    sp[2] = 0; sp[3] = BLK_Y; sp[4] = 800; sp[5] = BLK_Y + 100;
    lg("SURF block %08x moved to %d,%d,%d,%d\r\n", ecx, (int)sp[2], (int)sp[3], (int)sp[4], (int)sp[5]);
}
__attribute__((naked)) void st_surf(void) {          /* 0x5FCC00 (проба) */
    __asm__ volatile("pushal\n leal 32(%%esp), %%eax\n pushl %%eax\n pushl %%ecx\n call _surf_fix\n addl $8, %%esp\n popal\n jmp *_tr_surf\n" ::);
}


void __cdecl area_log(DWORD ecx, DWORD* sp) {
    DWORD ret = sp[0];
    if (ret < 0x620380 || ret >= 0x620960 || IsBadReadPtr(sp, 20)) return;
    if (TABS_ON) {
        static const DWORD ar[6] = {0x62047e, 0x62049d, 0x6204bc, 0x6204e2, 0x620508, 0x62052e};
        for (int i = 0; i < 6; i++) if (ret == ar[i]) { sp[1] = TAB_X + TAB_P * i; sp[2] = TAB_Y; sp[3] = TAB_X + TAB_P * i + 31; sp[4] = TAB_Y + 31; }
    }
    if (!first_time(ret * 11u + 0x9900000u)) return;
    lg("AREA ecx=%08x ret=%08x x1=%d y1=%d x2=%d y2=%d\r\n", ecx, ret, (int)sp[1], (int)sp[2], (int)sp[3], (int)sp[4]);
}
__attribute__((naked)) void st_area(void) {          /* 0x5FC9E0 thiscall, 4 арг. (проба) */
    __asm__ volatile("pushal\n leal 32(%%esp), %%eax\n pushl %%eax\n pushl %%ecx\n call _area_log\n addl $8, %%esp\n popal\n jmp *_tr_area\n" ::);
}


void __attribute__((naked)) call_quad(void* ecx, DWORD* a) {      /* cdecl-обёртка: thiscall оригинала 0x5E70E0 (10 аргументов, ret 0x28) через трамплин */
    __asm__ volatile(
        "movl 4(%%esp), %%ecx\n movl 8(%%esp), %%eax\n"
        "pushl 36(%%eax)\n pushl 32(%%eax)\n pushl 28(%%eax)\n pushl 24(%%eax)\n pushl 20(%%eax)\n"
        "pushl 16(%%eax)\n pushl 12(%%eax)\n pushl 8(%%eax)\n pushl 4(%%eax)\n pushl 0(%%eax)\n"
        "call *_tr_quad\n ret\n" ::);
}


void* __attribute__((naked)) thiscall1(void* fn, void* ecx, DWORD a) {   /* thiscall с одним аргументом (callee чистит стек) */
    __asm__ volatile("movl 4(%%esp), %%edx\n movl 8(%%esp), %%ecx\n pushl 12(%%esp)\n call *%%edx\n ret\n" ::);
}

void __attribute__((naked)) thiscall3(void* fn, void* ecx, const char* a, int b, int c) {
    __asm__ volatile("movl 4(%%esp), %%edx\n movl 8(%%esp), %%ecx\n pushl 20(%%esp)\n pushl 20(%%esp)\n pushl 20(%%esp)\n call *%%edx\n ret\n" ::);
}

/* ---------- заглушки ---------- */
__attribute__((naked)) void st_quad(void) {          /* 0x5E70E0 thiscall, ret 0x28 */
    __asm__ volatile(
        "pushal\n leal 32(%%esp), %%eax\n pushl %%ebp\n pushl %%ecx\n pushl %%eax\n call _quad_fix\n addl $12, %%esp\n popal\n"
        "jmp *_tr_quad\n" ::);
}
static void frames_create(DWORD item_batch) {
    DWORD tex = g_fr_tex, ctx = g_fr_ctx;
    (void)item_batch;
    if (!tex || !ctx || IsBadReadPtr((void*)(size_t)(ctx + 0x108), 8)) return;
    DWORD* list = (DWORD*)(size_t)*(DWORD*)(size_t)(ctx + 0x108);
    int n = *(int*)(size_t)(ctx + 0x10C), found = 0;
    if (n <= 0 || n > 4096 || IsBadReadPtr(list, n * 4)) return;
    for (int i = 0; i < n; i++) if (list[i] == g_fr_tab) found = 1;
    g_fr_pending = 0;
    if (!found) return;                                     /* экран уже закрыт */
    int made = 0;
    for (int r = 0; r < ROWS; r++) for (int c = 0; c < COLS; c++) {
        DWORD a[10]; memcpy(a, g_fr_args, 40);
        float x = (float)(X0 + PX * c) + 1.0f, y = (float)(Y0 + PY * r) + 0.5f;
        float f[4] = {x, y, x + (float)PX - 2.0f, y + (float)PY - 1.0f}, z = 7.8f;   /* на уровне кромки панели (7.8), иначе она закрывает верхний ряд */
        memcpy(&a[2], f, 16); memcpy(&a[0], &z, 4);
        a[6] = 16; a[7] = 16; a[8] = 112; a[9] = 112;                               /* плитка с узлом (v в игре снизу вверх) */
        DWORD b = (DWORD)(size_t)thiscall1((void*)0x5FF3C0, (void*)(size_t)ctx, g_fr_handle);
        if (!b) continue;
        call_quad((void*)(size_t)b, a);
        *(DWORD*)(size_t)(b + 0x280) = tex; made++;
    }
    lg("FRAMES %d quads, ctx=%08x (спрайтов было %d), tex=%08x\r\n", made, ctx, n, tex);
}
void __cdecl bdraw_log(DWORD self, DWORD ret) {
    if (g_fr_pending && ret == 0x5ED1F2 && !IsBadReadPtr((void*)(size_t)self, 0x284)) frames_create(self);
    if (IsBadReadPtr((void*)(size_t)self, 0x300)) return;
    if (DBG == 9 && !IsBadReadPtr((void*)(size_t)(self + 0x280), 4) && first_time(self * 7u + ret + 0x77))
        lg("TEX batch=%08x tex=%08x ret=%08x\r\n", self, *(DWORD*)(size_t)(self + 0x280), ret);
    return;
    if (!first_time(self * 7u + ret + 0x77)) return;
    DWORD* o = (DWORD*)(size_t)self;
    lg("BDRAW batch=%08x ret=%08x cnt220=%u f224=%g f228=%g f22c=%g\r\n", self, ret, o[0x220 / 4], *(float*)&o[0x224 / 4], *(float*)&o[0x228 / 4], *(float*)&o[0x22c / 4]);
}
__attribute__((naked)) void st_bdraw(void) {         /* 0x5E6D90 thiscall ecx=batch (проба) */
    __asm__ volatile("pushal\n pushl 32(%%esp)\n pushl %%ecx\n call _bdraw_log\n addl $8, %%esp\n popal\n jmp *_tr_bdraw\n" ::);
}
void __cdecl blit_log(DWORD self, DWORD ret) {
    if (IsBadReadPtr((void*)(size_t)self, 0x40)) return;
    { DWORD* w = (DWORD*)(size_t)self; if (w[9] == 0 && w[10] == 0 && (int)w[11] >= 640 && (int)w[12] >= 480 && w[3] == 4) g_scrw = (int)w[11]; }
    if (!first_time(self * 13u + 0x51)) return;
    DWORD* o = (DWORD*)(size_t)self;
    lg("BLIT surf=%08x ret=%08x rect=%d,%d,%d,%d flags=%x w=%d h=%d\r\n", self, ret, (int)o[9], (int)o[10], (int)o[11], (int)o[12], o[3], (int)o[5], (int)o[6]);
}
__attribute__((naked)) void st_blit(void) {          /* 0x5FDA80 thiscall ecx=поверхность (проба) */
    __asm__ volatile("pushal\n pushl 32(%%esp)\n pushl %%ecx\n call _blit_log\n addl $8, %%esp\n popal\n jmp *_tr_blit\n" ::);
}
__attribute__((naked)) void st_wheel(void) {         /* 0x6210F0 thiscall ecx=окно+0x94, 4 арг., ret 0x10 */
    __asm__ volatile(
        "pushal\n pushl 48(%%esp)\n pushl 48(%%esp)\n pushl 48(%%esp)\n pushl %%ecx\n call _wheel_fix\n addl $16, %%esp\n"
        "movl %%eax, 28(%%esp)\n popal\n testl %%eax, %%eax\n jz 1f\n movl $1, %%eax\n ret $16\n"
        "1: jmp *_tr_wheel\n" ::);
}
__attribute__((naked)) void st_inside(void) {        /* 0x5FFD30 fastcall(self,_,POINT) ret 8 */
    __asm__ volatile(
        "cmpl %%ecx, _g_win\n jne 1f\n"
        "pushl %%ecx\n pushl %%edx\n pushl 16(%%esp)\n pushl 16(%%esp)\n pushl %%ecx\n"
        "call _inside_grid\n addl $12, %%esp\n popl %%edx\n popl %%ecx\n"
        "testl %%eax, %%eax\n jz 1f\n movl $1, %%eax\n ret $8\n"
        "1: jmp *_tr_inside\n" ::);
}
__attribute__((naked)) void st_render(void) {       /* thiscall, 1 аргумент, ret 4 */
    __asm__ volatile("pushl 4(%%esp)\n pushl %%ecx\n call _render_wrap\n addl $8, %%esp\n ret $4\n" ::);
}
__attribute__((naked)) void st_item(void) {         /* 0x5ECA10: [esp]=ret, [esp+4]=1-й арг (из render), [esp+8]=указатель на структуру (ebp+0xc в функции) */
    __asm__ volatile(
        "cmpl $0x621D3A, (%%esp)\n jne 1f\n"
        "pushal\n pushl 40(%%esp)\n call _item_fix\n addl $4, %%esp\n popal\n"
        "1: jmp *_tr_item\n" ::);
}
__attribute__((naked)) void st_text(void) {         /* 0x5FDE20: ret 0x18; из render подписи пропускаем */
    __asm__ volatile(
        "pushal\n leal 32(%%esp), %%eax\n pushl %%eax\n pushl %%ecx\n call _text_fix\n addl $8, %%esp\n popal\n"
        "cmpl $0x621DF6, (%%esp)\n je 2f\n cmpl $0x621ED5, (%%esp)\n je 2f\n"
        "jmp *_tr_text\n"
        "2: xorl %%eax, %%eax\n ret $0x18\n" ::);
}
__attribute__((naked)) void st_gi(void) {           /* вместо 39 байт в GetItemAt, результат в eax */
    __asm__ volatile(
        "pushl %%ecx\n pushl %%edx\n"
        "pushl 0x20(%%esp)\n pushl 0x20(%%esp)\n pushl %%esi\n"
        "call _gi_idx\n addl $12, %%esp\n popl %%edx\n popl %%ecx\n ret\n" ::);
}
__attribute__((naked)) void st_clamp_edx(void) {    /* edx = f([esi+0x188]) */
    __asm__ volatile("pushl %%eax\n pushl %%ecx\n pushl 0x188(%%esi)\n call _clamp_rows\n addl $4, %%esp\n movl %%eax, %%edx\n popl %%ecx\n popl %%eax\n ret\n" ::);
}
__attribute__((naked)) void st_clamp_eax(void) {    /* eax = f([esi+0x1A0]); ecx, edx сохраняются */
    __asm__ volatile("pushl %%ecx\n pushl %%edx\n pushl 0x1a0(%%esi)\n call _clamp_rows\n addl $4, %%esp\n popl %%edx\n popl %%ecx\n ret\n" ::);
}

/* ---------- установка ---------- */
typedef struct { DWORD addr; int len; BYTE orig[40]; } Chk;
static const BYTE b_region[20] = {0x8b,0x86,0x80,0x01,0x00,0x00,0x8b,0xce,0x8d,0x50,0x64,0x52,0x68,0xee,0x02,0x00,0x00,0x50,0x6a,0x32};
static const BYTE b_gi[39] = {0x8b,0x54,0x24,0x10,0x8b,0x8e,0x50,0x01,0x00,0x00,0x83,0xc2,0xce,0x89,0x54,0x24,0x18,0xdb,0x44,0x24,0x18,0xd8,0x0d,0x9c,0xd0,0x73,0x00,0xd8,0x84,0x8e,0x5c,0x01,0x00,0x00,0xe8,0x71,0x65,0x0c,0x00};
static const BYTE b_cl1[6] = {0x8b,0x96,0x88,0x01,0x00,0x00};
static const BYTE b_cl2[6] = {0x8b,0x86,0xa0,0x01,0x00,0x00};
static const BYTE b_render[7] = {0x6a,0xff,0x68,0x58,0xca,0x72,0x00};
static const BYTE b_item[5] = {0x55,0x8b,0xec,0x6a,0xff};
static const BYTE b_blit[6] = {0x81,0xec,0x84,0x00,0x00,0x00};
static const BYTE b_wheel[7] = {0x8b,0x44,0x24,0x10,0x56,0x8b,0xf1};
static const BYTE b_bdraw[6] = {0x55,0x8b,0xec,0x83,0xec,0x5c};
static const BYTE b_quad[6] = {0x83,0xec,0x10,0x53,0x8b,0xd9};
static const BYTE b_inside[7] = {0x83,0xec,0x08,0x8b,0x44,0x24,0x0c};
static const BYTE b_surf[7] = {0x6a,0xff,0x68,0x5c,0xa7,0x72,0x00};
static const BYTE b_area[6] = {0x56,0x8b,0xf1,0x8b,0x46,0x04};
static const BYTE b_text[6] = {0x83,0xec,0x38,0x57,0x8b,0xf9};

static int same(DWORD a, const BYTE* b, int n) { return !IsBadReadPtr((void*)(size_t)a, n) && memcmp((void*)(size_t)a, b, n) == 0; }
static void put(DWORD a, const BYTE* b, int n) {
    DWORD old; VirtualProtect((void*)(size_t)a, n, PAGE_EXECUTE_READWRITE, &old);
    memcpy((void*)(size_t)a, b, n);
    VirtualProtect((void*)(size_t)a, n, old, &old);
    FlushInstructionCache(GetCurrentProcess(), (void*)(size_t)a, n);
}
static void jmp5(BYTE* d, DWORD from, void* to) { d[0] = 0xE9; *(DWORD*)(d + 1) = (DWORD)to - (from + 5); }
static void call5(BYTE* d, DWORD from, void* to) { d[0] = 0xE8; *(DWORD*)(d + 1) = (DWORD)to - (from + 5); }
static BYTE* make_tramp(DWORD addr, int len) {
    BYTE* t = (BYTE*)VirtualAlloc(NULL, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    memcpy(t, (void*)(size_t)addr, len);
    jmp5(t + len, (DWORD)(t + len), (void*)(size_t)(addr + len));
    return t;
}

static DWORD WINAPI worker(LPVOID p) {
    HMODULE self = (HMODULE)p;
    char path[MAX_PATH], ini[MAX_PATH];
    GetModuleFileNameA(self, path, MAX_PATH);
    char* sl = strrchr(path, '\\'); if (sl) *(sl + 1) = 0;
    lstrcpyA(ini, path); lstrcatA(ini, "ei_inv_grid.ini");
    char lp[MAX_PATH]; lstrcpyA(lp, path); lstrcatA(lp, "inv_grid.log");
    logf = CreateFileA(lp, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    lg("START inv_grid v10 (сетка с подложкой, вкладки под сеткой, блок параметров внизу) pid=%u\r\n", GetCurrentProcessId());
    COLS = GetPrivateProfileIntA("grid", "cols", COLS, ini); ROWS = GetPrivateProfileIntA("grid", "rows", ROWS, ini);
    X0 = GetPrivateProfileIntA("grid", "x0", X0, ini); Y0 = GetPrivateProfileIntA("grid", "y0", Y0, ini);
    PX = GetPrivateProfileIntA("grid", "pitch_x", PX, ini); PY = GetPrivateProfileIntA("grid", "pitch_y", PY, ini);
    SCALE100 = GetPrivateProfileIntA("grid", "scale_percent", SCALE100, ini);
    WHEEL_ROWS = GetPrivateProfileIntA("grid", "wheel_rows", 0, ini);
    BLK_ON = GetPrivateProfileIntA("block", "move", 1, ini); BLK_Y = GetPrivateProfileIntA("block", "y", 500, ini);
    COLX[0] = GetPrivateProfileIntA("block", "col0", 52, ini); COLX[1] = GetPrivateProfileIntA("block", "col1", 235, ini); COLX[2] = GetPrivateProfileIntA("block", "col2", 400, ini); COLX[3] = GetPrivateProfileIntA("block", "col3", 565, ini);
    TABS_ON = GetPrivateProfileIntA("tabs", "move", 1, ini); TAB_X = GetPrivateProfileIntA("tabs", "x", 6, ini); TAB_Y = GetPrivateProfileIntA("tabs", "y", 378, ini); TAB_P = GetPrivateProfileIntA("tabs", "pitch", 31, ini);
    FRAMES_ON = GetPrivateProfileIntA("grid", "empty_frames", 1, ini);
    { char e[16]; if (GetEnvironmentVariableA("INV_DBG", e, 16)) DBG = atoi(e); } BLK_Y = GetPrivateProfileIntA("block", "y", 500, ini);
    if (GetPrivateProfileIntA("grid", "enabled", 1, ini) == 0) { lg("disabled by ini\r\n"); return 0; }
    if (COLS < 1 || ROWS < 1 || COLS > 12 || ROWS > 12 || PX < 8 || PY < 8) { lg("bad ini values\r\n"); return 0; }
    lg("grid %dx%d x0=%d y0=%d pitch=%d,%d scale=%d%%\r\n", COLS, ROWS, X0, Y0, PX, PY, SCALE100);
    Sleep(3000);
    /* проверка ВСЕХ мест до первой правки */
    struct { const char* n; DWORD a; const BYTE* b; int l; } chk[] = {
        {"region8", 0x62052e, b_region, 20}, {"getitem", 0x621fa4, b_gi, 39}, {"clamp1", 0x620d96, b_cl1, 6}, {"clamp2", 0x621bcd, b_cl2, 6},
        {"render", 0x621b50, b_render, 7}, {"item", 0x5eca10, b_item, 5}, {"text", 0x5fde20, b_text, 6}, {"quad", 0x5e70e0, b_quad, 6}, {"inside", 0x5ffd30, b_inside, 7}, {"blit", 0x5fda80, b_blit, 6}, {"wheel", 0x6210f0, b_wheel, 7}, {"bdraw", 0x5e6d90, b_bdraw, 6}, {"surf", 0x5fcc00, b_surf, 7}, {"area", 0x5fc9e0, b_area, 6}};
    for (int i = 0; i < 14; i++) if (!same(chk[i].a, chk[i].b, chk[i].l)) { lg("ABORT: bytes differ at %s (%08x), nothing changed\r\n", chk[i].n, chk[i].a); return 0; }
    lg("all byte checks OK\r\n");
    tr_render = make_tramp(0x621b50, 7); tr_item = make_tramp(0x5eca10, 5); tr_text = make_tramp(0x5fde20, 6);
    tr_quad = make_tramp(0x5e70e0, 6); tr_inside = make_tramp(0x5ffd30, 7); tr_blit = make_tramp(0x5fda80, 6); tr_wheel = make_tramp(0x6210f0, 7); tr_bdraw = make_tramp(0x5e6d90, 6); tr_surf = make_tramp(0x5fcc00, 7); tr_area = make_tramp(0x5fc9e0, 6);
    BYTE buf[40];
    /* 1. область 8: mov ecx,esi; push y2; push x2; push y1; push x1 */
    memset(buf, 0x90, 20);
    int x2 = X0 + COLS * PX, y2 = Y0 + ROWS * PY, n = 0;
    if (X0 >= 128 || Y0 >= 128) { lg("ABORT: x0,y0 must be < 128\r\n"); return 0; }
    buf[n++] = 0x8b; buf[n++] = 0xce;                                    /* mov ecx,esi */
    buf[n++] = 0x68; *(DWORD*)(buf + n) = y2; n += 4;                    /* push y2 */
    buf[n++] = 0x68; *(DWORD*)(buf + n) = x2; n += 4;                    /* push x2 */
    buf[n++] = 0x6a; buf[n++] = (BYTE)Y0;                                /* push y1 */
    buf[n++] = 0x6a; buf[n++] = (BYTE)X0;                                /* push x1 */
    put(0x62052e, buf, 20);
    /* 2. GetItemAt */
    memset(buf, 0x90, 39); call5(buf, 0x621fa4, (void*)st_gi); put(0x621fa4, buf, 39);
    /* 3. пределы прокрутки */
    memset(buf, 0x90, 6); call5(buf, 0x620d96, (void*)st_clamp_edx); put(0x620d96, buf, 6);
    memset(buf, 0x90, 6); call5(buf, 0x621bcd, (void*)st_clamp_eax); put(0x621bcd, buf, 6);
    /* 4. хуки */
    memset(buf, 0x90, 7); jmp5(buf, 0x621b50, (void*)st_render); put(0x621b50, buf, 7);
    memset(buf, 0x90, 5); jmp5(buf, 0x5eca10, (void*)st_item); put(0x5eca10, buf, 5);
    memset(buf, 0x90, 6); jmp5(buf, 0x5fde20, (void*)st_text); put(0x5fde20, buf, 6);
    memset(buf, 0x90, 6); jmp5(buf, 0x5e70e0, (void*)st_quad); put(0x5e70e0, buf, 6);
    memset(buf, 0x90, 7); jmp5(buf, 0x5ffd30, (void*)st_inside); put(0x5ffd30, buf, 7);
    memset(buf, 0x90, 6); jmp5(buf, 0x5fda80, (void*)st_blit); put(0x5fda80, buf, 6);
    memset(buf, 0x90, 7); jmp5(buf, 0x6210f0, (void*)st_wheel); put(0x6210f0, buf, 7);
    memset(buf, 0x90, 6); jmp5(buf, 0x5e6d90, (void*)st_bdraw); put(0x5e6d90, buf, 6);
    memset(buf, 0x90, 7); jmp5(buf, 0x5fcc00, (void*)st_surf); put(0x5fcc00, buf, 7);
    memset(buf, 0x90, 6); jmp5(buf, 0x5fc9e0, (void*)st_area); put(0x5fc9e0, buf, 6);
    lg("PATCHES INSTALLED\r\n");
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r) {
    if (reason == DLL_PROCESS_ATTACH) {
        HMODULE pin;
        GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_PIN | GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, (LPCSTR)DllMain, &pin);
        DisableThreadLibraryCalls(h);
        CreateThread(NULL, 0, worker, (LPVOID)h, 0, NULL);
    }
    return TRUE;
}
