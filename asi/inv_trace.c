/* ei_inv_trace.asi - ДИАГНОСТИКА инвентаря (экран «Экипировка»), ничего не меняет в игре.
 * Пишет inv_trace.log: когда создаётся окно (0x620380), как меняются поля окна (вкладка, прокрутка, число предметов),
 * и редкие события мыши (клик, колесо, стрелки/вкладки). Горячие функции (рисование, попадание) НЕ перехватываются.
 * Поля окна читаются отдельным потоком раз в 100 мс (только чтение, под IsBadReadPtr).
 * Перед установкой хука проверяются байты начала функции; не совпали - хук не ставится. */
#include <windows.h>
#include <stdio.h>
#include <string.h>

#define NHOOK 5
typedef struct { DWORD addr; BYTE len; BYTE bytes[8]; const char* name; } Site;
static const Site sites[NHOOK] = {
    {0x620380, 5, {0x51,0x8a,0x44,0x24,0x08}, "set_layout"},   /* this=окно, arg1=флаг раскладки */
    {0x6212a0, 5, {0x8b,0x44,0x24,0x04,0x53}, "mousedown"},     /* обработчик нажатия окна: this=окно+0x94 */
    {0x6210f0, 5, {0x8b,0x44,0x24,0x10,0x56}, "wheel"},         /* колесо мыши */
    {0x620e10, 5, {0x8b,0x44,0x24,0x0c,0x53}, "btn_down"},      /* нажатие: стрелки/вкладки */
    {0x621f30, 5, {0x53,0x56,0x8b,0xf1,0x57}, "getitem"},       /* GetItemAt(x,y,out): this=окно; логируется ещё и результат */
};
BYTE* tramp[NHOOK];
extern DWORD gi_ret, gi_out;
void gi_thunk(void);
static HANDLE logf = INVALID_HANDLE_VALUE;
static volatile LONG total = 0;
static DWORD objs[8]; static volatile int nobj = 0;

static void wr(const char* s, int n) { DWORD w; if (logf != INVALID_HANDLE_VALUE && total < 40000) { WriteFile(logf, s, n, &w, NULL); InterlockedIncrement(&total); } }

void __cdecl probe_log(int id, DWORD self, DWORD* sp) {
    char buf[300];
    if (id == 0) {
        int i; for (i = 0; i < nobj; i++) if (objs[i] == self) break;
        if (i == nobj && nobj < 8) { objs[nobj] = self; nobj++; }
    }
    static int ngi = 0;
    if (id == 4 && ++ngi > 3000) return;
    int n = wsprintfA(buf, "%u %s this=%08x ret=%08x args: %08x %08x %08x %08x\r\n",
        GetTickCount(), sites[id].name, self, sp[0], sp[1], sp[2], sp[3], sp[4]);
    wr(buf, n);
    if (id == 3 && !IsBadReadPtr((void*)(size_t)(self + 0xb4), 8)) {      /* владелец окна: this+0xB8, метод vtbl[0xA8] получает предмет */
        DWORD owner = *(DWORD*)(self + 0xb8), arg = *(DWORD*)(self + 0xb4);
        if (owner && !IsBadReadPtr((void*)(size_t)owner, 4)) {
            DWORD vt = *(DWORD*)owner;
            if (!IsBadReadPtr((void*)(size_t)(vt + 0xa0), 0x20)) {
                DWORD a8 = *(DWORD*)(vt + 0xa8), b0 = *(DWORD*)(vt + 0xb0);
                n = wsprintfA(buf, "   owner=%08x ctx(+b4)=%08x vtbl=%08x A8=%08x B0=%08x A4=%08x AC=%08x\r\n",
                    owner, arg, vt, a8, b0, *(DWORD*)(vt + 0xa4), *(DWORD*)(vt + 0xac));
                wr(buf, n);
                DWORD fs[2] = {a8, b0};
                for (int k = 0; k < 2; k++) if (!IsBadReadPtr((void*)(size_t)fs[k], 32)) {
                    BYTE* q = (BYTE*)(size_t)fs[k];
                    n = wsprintfA(buf, "   fn%08x:", fs[k]);
                    for (int j = 0; j < 32; j++) n += wsprintfA(buf + n, " %02x", q[j]);
                    n += wsprintfA(buf + n, "\r\n"); wr(buf, n);
                }
            }
        }
    }
}

DWORD gi_ret;
void __cdecl probe_ret(DWORD eax, DWORD out) {
    char buf[300]; int n;
    static int ngi2 = 0;
    if (++ngi2 > 3000) return;
    DWORD outv = (out && !IsBadReadPtr((void*)(size_t)out, 4)) ? *(DWORD*)(size_t)out : 0xdeadbeef;
    n = wsprintfA(buf, "%u getitem -> item=%08x out=%08x", GetTickCount(), eax, outv);
    if (eax && !IsBadReadPtr((void*)(size_t)eax, 32)) {
        DWORD* d = (DWORD*)(size_t)eax;
        n += wsprintfA(buf + n, " item: %08x %08x %08x %08x %08x %08x %08x %08x", d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7]);
    }
    n += wsprintfA(buf + n, "\r\n"); wr(buf, n);
}
DWORD gi_out;

#define STUB(N) \
    __attribute__((naked)) static void stub##N(void) { \
        __asm__ volatile( \
            "pushal\n pushfl\n" \
            "leal 36(%%esp), %%eax\n" \
            "pushl %%eax\n pushl %%ecx\n pushl $" #N "\n" \
            "call _probe_log\n addl $12, %%esp\n" \
            "popfl\n popal\n" \
            "jmp *_tramp+" #N "*4\n" ::); }
STUB(0) STUB(1) STUB(2) STUB(3)
/* getitem: как STUB, но подменяет адрес возврата, чтобы записать результат (eax) и *out (одноптточный UI-поток, без реентрантности) */
__attribute__((naked)) static void stub4(void) {
    __asm__ volatile(
        "pushal\n pushfl\n"
        "movl 48(%%esp), %%eax\n movl %%eax, _gi_out\n"      /* arg3=out: ret на 36, x 40, y 44, out 48 */
        "leal 36(%%esp), %%eax\n"
        "pushl %%eax\n pushl %%ecx\n pushl $4\n"
        "call _probe_log\n addl $12, %%esp\n"
        "popfl\n popal\n"
        "popl _gi_ret\n"
        "pushl $_gi_thunk\n"
        "jmp *_tramp+16\n" ::);
}
__attribute__((naked)) void gi_thunk(void) {
    __asm__ volatile(
        "pushal\n pushfl\n"
        "pushl _gi_out\n pushl %%eax\n"
        "call _probe_ret\n addl $8, %%esp\n"
        "popfl\n popal\n"
        "pushl _gi_ret\n ret\n" ::);
}
static void (*stubs[NHOOK])(void) = {stub0,stub1,stub2,stub3,stub4};

/* снимок полей окна: вкладка, 6 смещений прокрутки, ожидаемая прокрутка, скорость, размер на момент обновления, размер списка, y-база, масштаб */
typedef struct { DWORD mode; DWORD sc[6]; DWORD pend, vel, cnt188, data, size, y, scale, filter, srcptr; } Snap;
static int snap(DWORD o, Snap* s) {
    if (IsBadReadPtr((void*)(size_t)(o + 0x148), 0x70)) return 0;
    s->mode = *(DWORD*)(o + 0x150);
    for (int i = 0; i < 6; i++) s->sc[i] = *(DWORD*)(o + 0x15c + 4 * i);
    s->pend = *(DWORD*)(o + 0x174); s->vel = *(DWORD*)(o + 0x178); s->cnt188 = *(DWORD*)(o + 0x188);
    s->data = *(DWORD*)(o + 0x19c); s->size = *(DWORD*)(o + 0x1a0);
    s->y = *(DWORD*)(o + 0x180); s->scale = *(DWORD*)(o + 0x184);
    s->filter = *(DWORD*)(o + 0x194); s->srcptr = *(DWORD*)(o + 0x1ac);
    return 1;
}
static float F(DWORD v) { float f; memcpy(&f, &v, 4); return f; }
static void fmtf(char* d, float f) { int i = (int)(f * 1000.0f); wsprintfA(d, "%d.%03d", i / 1000, (i < 0 ? -i : i) % 1000); }

static DWORD WINAPI poller(LPVOID p) {
    static Snap last[8];
    for (;;) {
        Sleep(100);
        for (int k = 0; k < nobj; k++) {
            Snap s;
            if (!snap(objs[k], &s)) continue;
            if (memcmp(&s, &last[k], sizeof s) == 0) continue;
            last[k] = s;
            char b[500], f[6][24], pe[24], ve[24];
            for (int i = 0; i < 6; i++) fmtf(f[i], F(s.sc[i]));
            fmtf(pe, F(s.pend)); fmtf(ve, F(s.vel));
            int n = wsprintfA(b, "%u STATE obj=%08x mode=%u scroll=[%s %s %s %s %s %s] pend=%s vel=%s size=%u size188=%u y=%u scale=%08x filter=%u data=%08x src=%08x\r\n",
                GetTickCount(), objs[k], s.mode, f[0], f[1], f[2], f[3], f[4], f[5], pe, ve, s.size, s.cnt188, s.y, s.scale, s.filter, s.data, s.srcptr);
            wr(b, n);
        }
    }
    return 0;
}

static DWORD WINAPI worker(LPVOID p) {
    char path[MAX_PATH];
    GetModuleFileNameA(NULL, path, MAX_PATH);
    char* s = strrchr(path, '\\'); if (s) *(s + 1) = 0;
    strcat(path, "inv_trace.log");
    logf = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (logf == INVALID_HANDLE_VALUE) {
        char t[MAX_PATH]; GetTempPathA(MAX_PATH, t); lstrcpyA(path, t); lstrcatA(path, "inv_trace.log");
        logf = CreateFileA(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    }
    char b[200]; DWORD w;
    { int n0 = wsprintfA(b, "START v2 pid=%u tick=%u\r\n", GetCurrentProcessId(), GetTickCount()); WriteFile(logf, b, n0, &w, NULL); }
    {
        wchar_t msg[1200], wp[MAX_PATH * 2];
        MultiByteToWideChar(CP_ACP, 0, path, -1, wp, MAX_PATH * 2);
        wsprintfW(msg, L"Плагин ei_inv_trace загружен.\nЖурнал: %s\n\nНажми OK, загрузи сохранение, открой инвентарь, прокрути рюкзак колесом и стрелками, переключи вкладки, кликни по предмету, возьми предмет мышью и положи обратно.", wp);
        MessageBoxW(NULL, msg, L"EI inv trace", MB_OK | MB_TOPMOST | MB_SETFOREGROUND);
    }
    { int n0 = wsprintfA(b, "OK pressed, installing hooks\r\n"); WriteFile(logf, b, n0, &w, NULL); }
    Sleep(2000);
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
        VirtualProtect(t, 8, old, &old);
        FlushInstructionCache(GetCurrentProcess(), t, 8);
        int n = wsprintfA(b, "HOOK %s at %08x\r\n", sites[i].name, sites[i].addr); WriteFile(logf, b, n, &w, NULL);
    }
    poller(NULL);
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r) {
    if (reason == DLL_PROCESS_ATTACH) {
        HMODULE pin;
        GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_PIN | GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, (LPCSTR)DllMain, &pin);
        DisableThreadLibraryCalls(h);
        CreateThread(NULL, 0, worker, NULL, 0, NULL);
    }
    return TRUE;
}
