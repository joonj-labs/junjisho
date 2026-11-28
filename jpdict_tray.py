"""System tray icon for junjisho (Windows Shell_NotifyIcon via ctypes, no packages).

Inputs:  .ico path, tooltip text, on_event(name) callback (called on the tray thread; names: open, settings, quit).
Outputs: tray icon; left-click = open, right-click menu = Open junjisho / Settings / Quit junjisho.
         Hidden window class TRAY_CLASS also takes WM_OPEN_REQUEST from a second app start (single instance).
Usage:   t = Tray(ico, "junjisho", cb); ok = t.start(); ...; t.stop()
"""
import ctypes
import ctypes.wintypes as wt
import threading

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

TRAY_CLASS = "JunjishoTrayWnd"
WM_TRAY = 0x8000 + 1            # WM_APP + 1: tray icon mouse event
WM_OPEN_REQUEST = 0x8000 + 2    # WM_APP + 2: second app start asks to open the window
WM_CLOSE, WM_DESTROY, WM_NULL = 0x0010, 0x0002, 0x0000
WM_LBUTTONUP, WM_RBUTTONUP = 0x0202, 0x0205
NIM_ADD, NIM_DELETE = 0, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 1, 2, 4
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
MF_STRING, MF_SEPARATOR = 0, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD = 0x2, 0x100
MENU = [(1, "Open junjisho", "open"), (2, "Settings", "settings"), (0, None, None), (3, "Quit junjisho", "quit")]

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", wt.HICON)]


user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.LoadImageW.restype = wt.HANDLE
user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.LPVOID]
user32.DestroyMenu.argtypes = [wt.HMENU]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DestroyWindow.argtypes = [wt.HWND]
user32.DestroyIcon.argtypes = [wt.HICON]
user32.FindWindowW.restype = wt.HWND
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
kernel32.GetModuleHandleW.restype = wt.HMODULE


def ask_running_copy_to_open():
    """Second start: post WM_OPEN_REQUEST to the running copy's tray window. Return True if found."""
    hwnd = user32.FindWindowW(TRAY_CLASS, None)
    if hwnd:
        user32.PostMessageW(hwnd, WM_OPEN_REQUEST, 0, 0)
    return bool(hwnd)


class Tray:
    def __init__(self, icon_path, tip, on_event):
        self.icon_path = str(icon_path)
        self.tip = tip[:127]
        self.on_event = on_event
        self.ok = False
        self.hwnd = None
        self.hicon = None
        self.taskbar_created = None
        self._ready = threading.Event()
        self._thread = None
        self._proc = WNDPROC(self._wndproc)      # keep a reference: ctypes callback must stay alive

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(3)
        return self.ok

    def stop(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
        if self._thread:
            self._thread.join(2)

    def _nid(self):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self.hicon
        nid.szTip = self.tip
        return nid

    def _add(self):
        return bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid())))

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName=TRAY_CLASS)
        user32.RegisterClassW(ctypes.byref(wc))           # 2nd call in same process fails: class exists, OK
        self.taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self.hwnd = user32.CreateWindowExW(0, TRAY_CLASS, "junjisho tray", 0, 0, 0, 0, 0,
                                           None, None, hinst, None)
        size = user32.GetSystemMetrics(49)                # SM_CXSMICON (DPI scaled)
        self.hicon = user32.LoadImageW(None, self.icon_path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
        self.ok = bool(self.hwnd and self.hicon and self._add())
        self._ready.set()
        if not self.hwnd:
            return
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _menu(self):
        m = user32.CreatePopupMenu()
        for cid, label, _ in MENU:
            user32.AppendMenuW(m, MF_SEPARATOR if cid == 0 else MF_STRING, cid, label)
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)             # else the menu does not close on outside click
        cmd = user32.TrackPopupMenu(m, TPM_RIGHTBUTTON | TPM_RETURNCMD, pt.x, pt.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(m)
        for cid, _, name in MENU:
            if cid and cid == cmd:
                self.on_event(name)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY:
            if lparam & 0xFFFF == WM_LBUTTONUP:
                self.on_event("open")
            elif lparam & 0xFFFF == WM_RBUTTONUP:
                self._menu()
            return 0
        if msg == WM_OPEN_REQUEST:
            self.on_event("open")
            return 0
        if msg == self.taskbar_created:                   # Explorer restarted: add the icon again
            self._add()
            return 0
        if msg == WM_CLOSE:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid()))
            if self.hicon:
                user32.DestroyIcon(self.hicon)
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
