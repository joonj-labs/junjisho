# junjisho: write (or read with -Get) the taskbar app ID (System.AppUserModel.ID) of a .lnk file.
# Same ID as APP_ID in jpdict_app.pyw -> running window + pinned / Start shortcut = 1 taskbar button, junjisho icon.
# Usage: powershell -NoProfile -File jpdict_appid.ps1 -Lnk <path> [-Id junjisho] [-Get]
param([Parameter(Mandatory = $true)][string]$Lnk, [string]$Id = "junjisho", [switch]$Get)

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class JsLnkAppId {
    [StructLayout(LayoutKind.Sequential, Pack = 4)] public struct PK { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Explicit, Size = 24)] public struct PV { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IPS {
        [PreserveSig] int GetCount(out uint c);
        [PreserveSig] int GetAt(uint i, out PK k);
        [PreserveSig] int GetValue(ref PK k, out PV v);
        [PreserveSig] int SetValue(ref PK k, ref PV v);
        [PreserveSig] int Commit();
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern void SHGetPropertyStoreFromParsingName(string path, IntPtr bc, int flags, ref Guid iid,
        [MarshalAs(UnmanagedType.Interface)] out IPS ps);
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref PV v);
    static PK Key() { PK k = new PK(); k.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"); k.pid = 5; return k; }
    static IPS Open(string path, int flags) {
        Guid iid = typeof(IPS).GUID; IPS ps; SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, flags, ref iid, out ps); return ps;
    }
    public static void Set(string path, string id) {
        IPS ps = Open(path, 2);                                   // GPS_READWRITE
        PK k = Key(); PV v = new PV(); v.vt = 31; v.p = Marshal.StringToCoTaskMemUni(id);   // VT_LPWSTR
        try { Marshal.ThrowExceptionForHR(ps.SetValue(ref k, ref v)); Marshal.ThrowExceptionForHR(ps.Commit()); }
        finally { Marshal.FreeCoTaskMem(v.p); Marshal.ReleaseComObject(ps); }
    }
    public static string Get(string path) {
        IPS ps = Open(path, 0); PK k = Key(); PV v;
        try {
            Marshal.ThrowExceptionForHR(ps.GetValue(ref k, out v));
            string s = v.vt == 31 ? Marshal.PtrToStringUni(v.p) : "";
            PropVariantClear(ref v); return s;
        } finally { Marshal.ReleaseComObject(ps); }
    }
}
"@

if ($Get) { [JsLnkAppId]::Get($Lnk) } else { [JsLnkAppId]::Set($Lnk, $Id) }
