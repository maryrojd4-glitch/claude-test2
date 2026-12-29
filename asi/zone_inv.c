/* ei_zone_inv.asi - экран «Экипировка» прямо из игровой зоны. Кнопка под миникартой и клавиша F11.
 * Кнопка лагеря на глобальной карте делает: 0x578560(0) («текущий конструктор» = лагерь) и 0x578b00(5)
 * («открыть экран 5 поверх текущего»). Здесь то же самое по клавише. Выход из экрана - штатный (0x578b20).
 * Перед вызовами проверяются байты обеих функций. Журнал zone_inv.log: все смены номера экрана.
 * ei_zone_inv.ini: [inv] key=122 (код клавиши, F11), screen=1 (номер экрана зоны); [button] show=1 x=706 y=168. */
#include <windows.h>
#include <string.h>

static HANDLE logf = INVALID_HANDLE_VALUE;
static int KEY = VK_F11, ONLY = 1;
static int last_id = -100, last_state = -100, was_down = 0;

static void lg(const char* fmt, ...) {
    char b[300]; va_list ap; va_start(ap, fmt); int n = wvsprintfA(b, fmt, ap); va_end(ap);
    DWORD w; if (logf != INVALID_HANDLE_VALUE) WriteFile(logf, b, n, &w, NULL);
}

static void screen_now(int* id, int* state) {
    *id = -1; *state = -1;
    BYTE* o; DWORD r;
    __asm__ volatile("call *%1" : "=a"(r) : "r"((DWORD)0x5699f0), "c"((DWORD)0x7af5b8) : "edx", "memory", "cc");
    o = (BYTE*)r;
    if (!o || IsBadReadPtr(o, 0x60)) return;
    *state = *(int*)(o + 0x20);
    BYTE* t = *(BYTE**)(o + 0x1c);
    if (t && !IsBadReadPtr(t + 0x100, 8)) *id = *(int*)(t + 0x100);
}

static void open_camp(void) {
    DWORD ax, cx, dx;
    /* thiscall, аргумент в стеке, функция сама снимает 4 байта (ret 4) */
    __asm__ volatile("pushl $0\n call *%3" : "=a"(ax), "=c"(cx), "=d"(dx) : "r"((DWORD)0x578560), "1"((DWORD)0x7afea6) : "memory", "cc");
    __asm__ volatile("pushl $5\n call *%3" : "=a"(ax), "=c"(cx), "=d"(dx) : "r"((DWORD)0x578b00), "1"((DWORD)0x7afea5) : "memory", "cc");
}

/* --- кнопка лагеря на экране зоны ---
 * Та же картинка, что на глобальной карте (атлас gipatsys, u 2..94, v 151..211), справа под миникартой.
 * Подменяется один вызов отрисовки в сборке панели героя (0x645D2E, значки заклинаний): после родного квадрата
 * добавляется свой. Начало функции 0x5E70E0 не трогаем - плагин инвентаря ставит туда свой перехват. */
static int BTN = 1, BX = 706, BY = 168, BW = 92, BH = 60;       /* в координатах интерфейса 800x600 */
static volatile int btn_drawn = 0;
DWORD g_hctx = 0, g_hbatch = 0;
static volatile DWORD btn_wait = 0;
static float f32(DWORD v) { float f; memcpy(&f, &v, 4); return f; }
static DWORD dw(float f) { DWORD v; memcpy(&v, &f, 4); return v; }
typedef void (__attribute__((thiscall)) *quad_t)(void*, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD);
typedef void* (__attribute__((thiscall)) *batch_t)(void*, int);
typedef void (__attribute__((thiscall)) *tex_t)(void*, const char*, int, int);

static BYTE* pend_ctx = 0; static DWORD pend_batch = 0;

static int in_list(BYTE* ctx, DWORD batch) {
    if (!ctx || IsBadReadPtr(ctx + 0xF8, 24)) return 0;
    DWORD* l = *(DWORD**)(ctx + 0x108); int n = *(int*)(ctx + 0x10C);
    if (n <= 0 || n > 4096 || IsBadReadPtr(l, n * 4)) return 0;
    for (int i = 0; i < n; i++) if (l[i] == batch) return n;
    return 0;
}

/* рисуем не во время сборки панели (она потом распоряжается своими порциями по номерам), а после неё */
static void draw_button(BYTE* ctx) {
    int count = in_list(ctx, pend_batch);
    if (!count) return;                                        /* панель уже закрыта */
    int n0 = *(int*)(ctx + 0xFC);
    ((tex_t)0x5FEF20)(ctx, "gipatsys", 3, 0);
    int n = *(int*)(ctx + 0xFC);
    DWORD* list = *(DWORD**)(ctx + 0xF8);
    if (n != n0 + 1 || n > 64 || IsBadReadPtr(list, n * 4)) { lg("button: texture not loaded (%d -> %d)\r\n", n0, n); return; }
    BYTE* b = (BYTE*)((batch_t)0x5FF3C0)(ctx, 0);
    if (!b) return;
    ((quad_t)0x5E70E0)(b, dw(3.0f), dw(100.0f), dw((float)BX), dw((float)BY), dw((float)(BX + BW)), dw((float)(BY + BH)), 2, 151, 94, 211);
    *(DWORD*)(b + 0x280) = list[n - 1];
    btn_drawn = 1;
    lg("button drawn at %d,%d (batches before %d, textures %d)\r\n", BX, BY, count, n);
}

void __cdecl after_quad(DWORD y1) {
    if (BTN && (int)f32(y1) == 38) { pend_ctx = (BYTE*)g_hctx; pend_batch = g_hbatch; btn_wait = GetTickCount(); }
}

/* вызывается вместо 0x5E70E0: ecx = порция, в стеке 10 аргументов; esi = панель. Сначала родной вызов, потом кнопка */
__attribute__((naked)) void st_btn(void) {
    __asm__ volatile(
        "movl %%esi, _g_hctx\n movl %%ecx, _g_hbatch\n"
        "pushl 40(%%esp)\n pushl 40(%%esp)\n pushl 40(%%esp)\n pushl 40(%%esp)\n pushl 40(%%esp)\n"
        "pushl 40(%%esp)\n pushl 40(%%esp)\n pushl 40(%%esp)\n pushl 40(%%esp)\n pushl 40(%%esp)\n"
        "movl $0x5e70e0, %%eax\n call *%%eax\n"
        "pushal\n pushl 48(%%esp)\n call _after_quad\n addl $4, %%esp\n popal\n"
        "ret $40\n" ::);
}

static void button_install(void) {
    static const BYTE c[] = {0xe8};
    BYTE* site = (BYTE*)0x645d2e;
    if (memcmp(site, c, 1) || 0x645d33 + *(int*)(site + 1) != 0x5e70e0) { lg("button: call site differs, no button\r\n"); BTN = 0; return; }
    DWORD old; if (!VirtualProtect(site, 5, PAGE_EXECUTE_READWRITE, &old)) return;
    *(int*)(site + 1) = (int)((DWORD)st_btn - 0x645d33);
    VirtualProtect(site, 5, old, &old);
    FlushInstructionCache(GetCurrentProcess(), site, 5);
    lg("button hook installed\r\n");
}

/* щелчок по кнопке игре не отдаём (иначе герой пойдёт в эту точку) */
static void mouse(LPMSG m, int remove) {
    if (m->message < WM_LBUTTONDOWN || m->message > WM_LBUTTONDBLCLK || !BTN || !btn_drawn) return;
    int id, st; screen_now(&id, &st);
    if (id != 1 || st != 2) return;
    RECT rc; if (!GetClientRect(m->hwnd, &rc) || rc.right < 1 || rc.bottom < 1) return;
    int x = (short)LOWORD(m->lParam) * 800 / rc.right, y = (short)HIWORD(m->lParam) * 600 / rc.bottom;
    if (x < BX || x >= BX + BW || y < BY || y >= BY + BH) return;
    if (remove && m->message != WM_LBUTTONUP) { lg("button: click %d,%d -> open camp\r\n", x, y); open_camp(); }
    m->message = WM_NULL;
}

static void tick(void) {
    static DWORD prev = 0; static int busy = 0;
    DWORD now = GetTickCount();
    if (busy || now - prev < 30) return;
    busy = 1; prev = now;
    int id, st; screen_now(&id, &st);
    if (id != last_id || st != last_state) { last_id = id; last_state = st; lg("screen=%d state=%d\r\n", id, st); }
    if (pend_ctx && id == 1 && st == 2 && now - btn_wait > 300) { BYTE* c = pend_ctx; pend_ctx = 0; draw_button(c); }
    int down = (GetAsyncKeyState(KEY) & 0x8000) != 0;
    if (down && !was_down) {
        if (ONLY < 0 || id == ONLY) { lg("key: open camp from screen %d state %d\r\n", id, st); open_camp(); lg("key: called\r\n"); }
        else lg("key: ignored on screen %d\r\n", id);
    }
    was_down = down;
    busy = 0;
}

typedef BOOL (WINAPI *peek_t)(LPMSG, HWND, UINT, UINT, UINT);
static peek_t real_peek;
static BOOL WINAPI my_peek(LPMSG m, HWND h, UINT lo, UINT hi, UINT rm) {
    tick();
    BOOL r = real_peek(m, h, lo, hi, rm);
    if (r && m && (rm & PM_REMOVE)) mouse(m, 1);
    return r;
}

typedef BOOL (WINAPI *get_t)(LPMSG, HWND, UINT, UINT);
static get_t real_get;
static BOOL WINAPI my_get(LPMSG m, HWND h, UINT lo, UINT hi) { BOOL r = real_get(m, h, lo, hi); if (r > 0 && m) mouse(m, 1); return r; }

/* Проверка клавиши живёт в цикле сообщений самой игры (главный поток): подменяем PeekMessageA в таблице импорта.
 * Таймер окна не годился - в игре WM_TIMER не доставлялся. */
static void setup(void) {
    static const BYTE a[] = {0x6a, 0x00, 0xb9, 0x60, 0xff, 0x7a, 0x00, 0xe8};
    static const BYTE b[] = {0x8b, 0x44, 0x24, 0x04, 0xb9, 0xb8, 0xf5, 0x7a, 0x00, 0x50};
    if (memcmp((void*)0x578560, a, sizeof a) || memcmp((void*)0x578b00, b, sizeof b)) { lg("другая версия game.exe - ничего не делаю\r\n"); return; }
    void** slot = (void**)0x73b458;
    DWORD old;
    if (!VirtualProtect(slot, 4, PAGE_READWRITE, &old)) return;
    real_peek = (peek_t)*slot;
    *slot = (void*)my_peek;
    VirtualProtect(slot, 4, old, &old);
    slot = (void**)0x73b454;
    if (VirtualProtect(slot, 4, PAGE_READWRITE, &old)) { real_get = (get_t)*slot; *slot = (void*)my_get; VirtualProtect(slot, 4, old, &old); }
    lg("hooked, key=%d only=%d\r\n", KEY, ONLY);
    if (BTN) button_install();
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID r) {
    (void)r;
    if (reason == DLL_PROCESS_ATTACH) {
        char p[MAX_PATH]; GetModuleFileNameA(inst, p, MAX_PATH);
        char* dot = strrchr(p, '.');
        if (dot) {
            lstrcpyA(dot, ".ini");
            KEY = GetPrivateProfileIntA("inv", "key", VK_F11, p);
            ONLY = (int)GetPrivateProfileIntA("inv", "screen", 1, p);
            BTN = GetPrivateProfileIntA("button", "show", 1, p);
            BX = GetPrivateProfileIntA("button", "x", BX, p); BY = GetPrivateProfileIntA("button", "y", BY, p);
        }
        logf = CreateFileA("zone_inv.log", GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, 0, NULL);
        setup();
    }
    return TRUE;
}
