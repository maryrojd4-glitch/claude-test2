/* ei_layout_probe.asi - ДИАГНОСТИЧЕСКИЙ плагин: ничего не меняет в игре, только пишет в layout_probe.log
 * координаты/параметры вызовов (v2: только 5 редких функций, без заморозки потоков (она роняла игру на загрузке)) функций интерфейса лагеря (инвентарь), чтобы найти, где задаётся раскладка ячеек.
 * Адреса и начала функций взяты из game.exe (Dejavu/PZ-1, база 0x400000); перед установкой хука начало проверяется,
 * если байты не совпадают - хук не ставится. Удалить плагин = удалить файл .asi. */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <tlhelp32.h>

#define NHOOK 5
#define MAXLOG 30000

typedef struct { DWORD addr; BYTE len; BYTE bytes[8]; const char* name; } Site;
static const Site sites[NHOOK] = {
    {0x5e70e0, 6, {0x83,0xec,0x10,0x53,0x8b,0xd9}, "ui_e70e0"},
    {0x5e7680, 6, {0x83,0xec,0x18,0x53,0x8b,0xd9}, "ui_e7680"},
    {0x5e8450, 6, {0x83,0xec,0x20,0x53,0x8b,0xd9}, "ui_e8450"},
    {0x5eca10, 5, {0x55,0x8b,0xec,0x6a,0xff}, "item_draw"},
    {0x5ee310, 5, {0x56,0x8d,0x54,0x24,0x0c}, "slot_click"},
};
BYTE* tramp[NHOOK];
static HANDLE logf = INVALID_HANDLE_VALUE;
static volatile LONG total = 0;
static DWORD seen[NHOOK][512];
static int nseen[NHOOK];

void __cdecl probe_log(int id, DWORD self, DWORD* sp) {
    if (total > MAXLOG || logf == INVALID_HANDLE_VALUE) return;
    /* дедупликация: пропускаем повторы одинаковых (id, this, аргументы) */
    DWORD h = (DWORD)id * 2654435761u ^ self;
    for (int i = 0; i < 8; i++) h = (h * 16777619u) ^ sp[1 + i];
    for (int i = 0; i < nseen[id]; i++) if (seen[id][i] == h) return;
    if (nseen[id] < 512) seen[id][nseen[id]++] = h;
    char buf[400];
    int n = wsprintfA(buf, "%s this=%08x ret=%08x args:", sites[id].name, self, sp[0]);
    for (int i = 0; i < 8; i++) n += wsprintfA(buf + n, " %08x", sp[1 + i]);
    buf[n++] = '\r'; buf[n++] = '\n';
    DWORD w; WriteFile(logf, buf, n, &w, NULL);
    InterlockedIncrement(&total);
}

/* заглушка: сохранить регистры, вызвать probe_log(id, ecx, esp_at_entry), перейти на трамплин */
#define STUB(N) \
    __attribute__((naked)) static void stub##N(void) { \
        __asm__ volatile( \
            "pushal\n pushfl\n" \
            "leal 36(%%esp), %%eax\n" \
            "pushl %%eax\n pushl %%ecx\n pushl $" #N "\n" \
            "call _probe_log\n addl $12, %%esp\n" \
            "popfl\n popal\n" \
            "jmp *_tramp+" #N "*4\n" ::); }
STUB(0) STUB(1) STUB(2) STUB(3) STUB(4)
static void (*stubs[NHOOK])(void) = {stub0,stub1,stub2,stub3,stub4};

__attribute__((unused)) static void freeze(int on) {
    static HANDLE th[256]; static int n;
    if (on) {
        n = 0;
        HANDLE sn = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
        THREADENTRY32 e; e.dwSize = sizeof e;
        if (sn != INVALID_HANDLE_VALUE && Thread32First(sn, &e)) do {
            if (e.th32OwnerProcessID == GetCurrentProcessId() && e.th32ThreadID != GetCurrentThreadId() && n < 256) {
                HANDLE h = OpenThread(THREAD_SUSPEND_RESUME, FALSE, e.th32ThreadID);
                if (h) { SuspendThread(h); th[n++] = h; }
            }
        } while (Thread32Next(sn, &e));
        if (sn != INVALID_HANDLE_VALUE) CloseHandle(sn);
    } else {
        for (int i = 0; i < n; i++) { ResumeThread(th[i]); CloseHandle(th[i]); }
    }
}

static char logpath[MAX_PATH * 2];
static DWORD logerr;

static DWORD WINAPI worker(LPVOID p) {
    char path[MAX_PATH];
    GetModuleFileNameA(NULL, path, MAX_PATH);
    char* s = strrchr(path, '\\'); if (s) *(s + 1) = 0;
    strcat(path, "layout_probe.log");
    lstrcpyA(logpath, path);
    logf = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (logf == INVALID_HANDLE_VALUE) {        /* папка игры недоступна для записи - пишем во временную */
        logerr = GetLastError();
        char t[MAX_PATH]; GetTempPathA(MAX_PATH, t);
        lstrcpyA(logpath, t); lstrcatA(logpath, "layout_probe.log");
        logf = CreateFileA(logpath, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    }
    char b[200]; DWORD w;
    {   /* видимый признак, что плагин загрузился */
        wchar_t msg[1200]; wchar_t wp[MAX_PATH * 2];
        MultiByteToWideChar(CP_ACP, 0, logpath, -1, wp, MAX_PATH * 2);
        wsprintfW(msg, L"Плагин ei_layout_probe загружен.\nЖурнал: %s\n(ошибка записи в папку игры: %lu)\n\nНажми OK и откройте инвентарь.", wp, logerr);
        MessageBoxW(NULL, msg, L"EI layout probe", MB_OK | MB_TOPMOST | MB_SETFOREGROUND);
    }
    Sleep(2000); /* пусть игра распакуется/инициализируется */
    for (int i = 0; i < NHOOK; i++) {
        BYTE* t = (BYTE*)(size_t)sites[i].addr;
        int ok = !IsBadReadPtr(t, 8) && memcmp(t, sites[i].bytes, sites[i].len) == 0;
        if (!ok) { int n = wsprintfA(b, "SKIP %s: bytes differ\r\n", sites[i].name); WriteFile(logf, b, n, &w, NULL); continue; }
        BYTE* tr = (BYTE*)VirtualAlloc(NULL, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
        memcpy(tr, t, sites[i].len);
        tr[sites[i].len] = 0xE9;
        *(DWORD*)(tr + sites[i].len + 1) = (DWORD)(t + sites[i].len) - (DWORD)(tr + sites[i].len + 5);
        tramp[i] = tr;
        DWORD old;
        VirtualProtect(t, 8, PAGE_EXECUTE_READWRITE, &old);
        t[0] = 0xE9;
        *(DWORD*)(t + 1) = (DWORD)stubs[i] - (DWORD)(t + 5);
        for (int k = 5; k < sites[i].len; k++) t[k] = 0x90;
        VirtualProtect(t, 8, old, &old);
        FlushInstructionCache(GetCurrentProcess(), t, 8);
        int n = wsprintfA(b, "HOOK %s at %08x\r\n", sites[i].name, sites[i].addr); WriteFile(logf, b, n, &w, NULL);
    }
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r) {
    if (reason == DLL_PROCESS_ATTACH) {
        HMODULE pin;
        GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_PIN | GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, (LPCSTR)DllMain, &pin);  /* чтобы загрузчик Miles не выгрузил */
        DisableThreadLibraryCalls(h);
        CreateThread(NULL, 0, worker, NULL, 0, NULL);
    }
    return TRUE;
}
