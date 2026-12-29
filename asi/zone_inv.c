/* ei_zone_inv.asi - экран «Экипировка» прямо из игровой зоны. ПРОБНАЯ версия.
 * Кнопка лагеря на глобальной карте делает: 0x578560(0) («текущий конструктор» = лагерь) и 0x578b00(5)
 * («открыть экран 5 поверх текущего»). Здесь то же самое по клавише. Выход из экрана - штатный (0x578b20).
 * Перед вызовами проверяются байты обеих функций. Журнал zone_inv.log: все смены номера экрана.
 * ei_zone_inv.ini: [inv] key=122 (код клавиши, F11), screen=-1 (открывать только из экрана с этим номером). */
#include <windows.h>
#include <string.h>

static HANDLE logf = INVALID_HANDLE_VALUE;
static WNDPROC old_proc;
static int KEY = VK_F11, ONLY = -1;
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

static LRESULT CALLBACK proc(HWND h, UINT m, WPARAM w, LPARAM l) {
    if (m == WM_TIMER && w == 0x5A49) {
        int id, st; screen_now(&id, &st);
        if (id != last_id || st != last_state) { last_id = id; last_state = st; lg("screen=%d state=%d\r\n", id, st); }
        int down = (GetAsyncKeyState(KEY) & 0x8000) != 0;
        if (down && !was_down) {
            if (ONLY < 0 || id == ONLY) { lg("key: open camp from screen %d state %d\r\n", id, st); open_camp(); lg("key: called\r\n"); }
            else lg("key: ignored on screen %d\r\n", id);
        }
        was_down = down;
        return 0;
    }
    return CallWindowProcA(old_proc, h, m, w, l);
}

static BOOL CALLBACK find(HWND h, LPARAM p) {
    DWORD pid; GetWindowThreadProcessId(h, &pid);
    if (pid == GetCurrentProcessId() && IsWindowVisible(h)) { *(HWND*)p = h; return FALSE; }
    return TRUE;
}

static DWORD WINAPI setup(LPVOID unused) {
    (void)unused;
    static const BYTE a[] = {0x6a, 0x00, 0xb9, 0x60, 0xff, 0x7a, 0x00, 0xe8};
    static const BYTE b[] = {0x8b, 0x44, 0x24, 0x04, 0xb9, 0xb8, 0xf5, 0x7a, 0x00, 0x50};
    if (memcmp((void*)0x578560, a, sizeof a) || memcmp((void*)0x578b00, b, sizeof b)) { lg("другая версия game.exe - ничего не делаю\r\n"); return 0; }
    for (int i = 0; i < 600; i++) {
        HWND h = 0; EnumWindows(find, (LPARAM)&h);
        if (h) {
            Sleep(3000);
            old_proc = (WNDPROC)SetWindowLongA(h, GWL_WNDPROC, (LONG)proc);
            SetTimer(h, 0x5A49, 50, NULL);
            lg("window hooked, key=%d only=%d\r\n", KEY, ONLY);
            return 0;
        }
        Sleep(200);
    }
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID r) {
    (void)r;
    if (reason == DLL_PROCESS_ATTACH) {
        char p[MAX_PATH]; GetModuleFileNameA(inst, p, MAX_PATH);
        char* dot = strrchr(p, '.');
        if (dot) {
            lstrcpyA(dot, ".ini");
            KEY = GetPrivateProfileIntA("inv", "key", VK_F11, p);
            ONLY = (int)GetPrivateProfileIntA("inv", "screen", -1, p);
        }
        logf = CreateFileA("zone_inv.log", GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, 0, NULL);
        CloseHandle(CreateThread(NULL, 0, setup, NULL, 0, NULL));
    }
    return TRUE;
}
