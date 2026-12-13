/* dinput.dll - маленький «загрузчик плагинов»: игра подключает DINPUT.dll из своей папки раньше системной, этот файл
 * сначала загружает все ei_*.asi из папки игры, а затем передаёт вызов настоящему dinput.dll из системной папки.
 * Нужен только если сама игра (Miles) не загружает наш .asi. Удалить dinput.dll = вернуть игру как была. */
#include <windows.h>
#include <string.h>

typedef HRESULT (WINAPI *PFN)(HINSTANCE, DWORD, const GUID*, LPVOID*, LPUNKNOWN);
static PFN real;
static volatile LONG once;

static void load_plugins(void) {
    char dir[MAX_PATH], pat[MAX_PATH], full[MAX_PATH];
    GetModuleFileNameA(NULL, dir, MAX_PATH);
    char* s = strrchr(dir, '\\'); if (s) *(s + 1) = 0;
    lstrcpyA(pat, dir); lstrcatA(pat, "ei_*.asi");
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do { lstrcpyA(full, dir); lstrcatA(full, fd.cFileName); LoadLibraryA(full); } while (FindNextFileA(h, &fd));
    FindClose(h);
}

HRESULT WINAPI DirectInputCreateEx(HINSTANCE h, DWORD v, const GUID* riid, LPVOID* out, LPUNKNOWN u) {
    if (InterlockedExchange(&once, 1) == 0) load_plugins();
    if (!real) {
        char p[MAX_PATH]; GetSystemDirectoryA(p, MAX_PATH); lstrcatA(p, "\\dinput.dll");
        HMODULE m = LoadLibraryA(p);
        if (m) real = (PFN)GetProcAddress(m, "DirectInputCreateEx");
    }
    return real ? real(h, v, riid, out, u) : E_FAIL;
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD r, LPVOID x) { return TRUE; }
