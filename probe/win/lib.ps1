$ErrorActionPreference = "Continue"
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class Inp {
    [StructLayout(LayoutKind.Sequential)] public struct MOUSEINPUT { public int dx; public int dy; public uint mouseData; public uint dwFlags; public uint time; public IntPtr dwExtraInfo; }
    [StructLayout(LayoutKind.Explicit)] public struct INPUT { [FieldOffset(0)] public uint type; [FieldOffset(8)] public MOUSEINPUT mi; }
    [DllImport("user32.dll")] public static extern uint SendInput(uint n, INPUT[] inputs, int size);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    public static void Click(int x, int y) {
        SetCursorPos(x, y);
        var a = new INPUT[3];
        a[0].type = 0; a[0].mi.dwFlags = 0x0001;
        a[1].type = 0; a[1].mi.dwFlags = 0x0002;
        a[2].type = 0; a[2].mi.dwFlags = 0x0004;
        SendInput(3, a, Marshal.SizeOf(typeof(INPUT)));
    }
}
"@
[Inp]::SetProcessDPIAware() | Out-Null

function Shot($path) {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
}

function AppElements($procId) {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $cond = New-Object System.Windows.Automation.PropertyCondition ([System.Windows.Automation.AutomationElement]::ProcessIdProperty), $procId
    $wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)
    $out = @()
    foreach ($w in $wins) {
        $out += $w
        $all = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
        foreach ($e in $all) { $out += $e }
    }
    return $out
}

function DumpTree($procId, $path) {
    $lines = @()
    foreach ($e in (AppElements $procId)) {
        try {
            $c = $e.Current
            $lines += "{0}|{1}|{2}|{3}" -f $c.ControlType.ProgrammaticName, $c.Name, $c.ClassName, $c.BoundingRectangle
        } catch {}
    }
    $lines | Set-Content $path
}

function FindByName($procId, $pattern) {
    foreach ($e in (AppElements $procId)) {
        try { if ($e.Current.Name -match $pattern) { return $e } } catch {}
    }
    return $null
}

function Press($el) {
    try {
        $p = $el.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
        $p.Invoke(); return "invoke"
    } catch {
        $r = $el.Current.BoundingRectangle
        [Inp]::Click([int]($r.X + $r.Width / 2), [int]($r.Y + $r.Height / 2)); return "click"
    }
}

function WaitFor($seconds, [scriptblock]$cond) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) { $v = & $cond; if ($v) { return $v }; Start-Sleep -Milliseconds 500 }
    return $null
}
